import ast
import functools
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from tools._lib import ROOT, any_match, fail, main, run as shell

USAGE = """usage: python -m tools.selftests [--changed [BASE]] [--jobs N] [NAME ...] | list | selftest
  no argument    run each selftest, side by side
  --changed      run only the selftests that the changes since BASE reach, by default since HEAD
  NAME           run the selftests of these tools"""
# the selftest of each tool; a tool that another selftest runs whole has no entry
NAMES = (
    "agent_report", "architecture", "audit", "benchmark", "build_wiki_bundle", "check", "check_names", "context", "docs_lint", "experiment", "licenses",
    "local_status", "measurements", "migrate", "milestone_create", "plan_close", "pre_write", "progress", "project", "project_takeover", "provider", "reports", "review_yield",
    "routing", "rule_ids", "security", "setup", "setup_finding", "setup_release", "setup_update", "step_close", "team", "wiki_check", "wiki_write", "workers",
    "benchmarks.trials", "benchmarks.run", "benchmarks.series", "benchmarks.tuning",
)
# the selftests that build a project from the files of a folder outside tools/
FIXTURES = [
    (["docs/rulesets/**"], ["rule_ids", "context", "check", "check_names", "project", "docs_lint", "wiki_write"]),
    ([".agents/**", "docs/**", "*.md"], ["check_names"]),
    ([".agents/**", "AGENTS.md"], ["provider", "context", "project"]),
    (["docs/wiki/**", "docs/WIKI_PLAN.md"], ["wiki_check", "build_wiki_bundle", "wiki_write"]),
    (["docs/.ignore"], ["wiki_write", "project", "project_takeover"]),
    (["tools/migrations/**"], ["migrate", "setup_update", "check_names"]),
    (["tools/setup_manifest.toml", ".vale.ini", "tools/vale/**"], ["setup_update", "setup_release", "project_takeover", "check", "docs_lint"]),
]
# a selftest that copies the whole tools folder into its project runs for each change of a tool
COPIES = ("check", "context", "measurements", "progress", "project", "project_takeover", "reports", "setup", "setup_update", "wiki_write")


def existing():
    """The selftests of this checkout. A project holds no maintainer tool."""
    return [name for name in NAMES if (ROOT / "tools" / (name.replace(".", "/") + ".py")).is_file()]


@functools.cache
def imports(path):
    """The modules of tools/ that a file imports, as paths."""
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError, UnicodeDecodeError):
        return set()
    found = set()
    for node in ast.walk(tree):
        names = []
        if isinstance(node, ast.ImportFrom) and node.module and node.module.split(".")[0] == "tools":
            names = [node.module] + [f"{node.module}.{item.name}" for item in node.names]
        elif isinstance(node, ast.Import):
            names = [item.name for item in node.names if item.name.split(".")[0] == "tools"]
        for name in names:
            file = ROOT / (name.replace(".", "/") + ".py")
            if file.is_file():
                found.add(file.relative_to(ROOT).as_posix())
    return found


def reach(name):
    """The files of tools/ that the selftest of a tool loads: the tool, its test file and each import of them."""
    start = f"tools/{name.replace('.', '/')}.py"
    seen, pending = set(), [start, start.removesuffix(".py") + "_test.py"]
    while pending:
        file = pending.pop()
        if file in seen or not (ROOT / file).is_file():
            continue
        seen.add(file)
        pending += imports(ROOT / file)
    return seen


def affected(changed, names):
    """The selftests that a list of changed files reaches."""
    found = set()
    for patterns, tests in FIXTURES:
        if any(any_match(file, patterns) for file in changed):
            found |= set(tests)
    tools = [file for file in changed if file.startswith("tools/") and file.endswith(".py")]
    if tools:
        found |= set(COPIES)
        found |= {name for name in names if reach(name) & set(tools)}
    return [name for name in names if name in found]


def changed_files(base):
    code, output = shell(["git", "diff", "--name-only", "--no-renames", base])
    if code:
        fail(f"git diff {base} failed: {output.strip()}")
    code, more = shell(["git", "ls-files", "--others", "--exclude-standard"])
    return sorted({line.strip() for line in (output + "\n" + more).split("\n") if line.strip()})


def one(name):
    start = time.time()
    result = subprocess.run([sys.executable, "-B", "-m", f"tools.{name}", "selftest"], cwd=ROOT, capture_output=True, encoding="utf-8", errors="replace")
    return name, result.returncode, (result.stdout + result.stderr).strip(), time.time() - start


def sweep(names, jobs):
    """Runs the selftests side by side. Prints each result and returns the names that failed."""
    start, failed = time.time(), []
    with ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
        for name, code, output, seconds in pool.map(one, names):
            last = output.split("\n")[-1] if output else ""
            print(f"{'ok  ' if code == 0 else 'FAIL'} {seconds:6.1f}s {name}" + ("" if code == 0 else f"\n{output}") + (f": {last}" if code == 0 and "passed" not in last else ""))
            if code:
                failed.append(name)
    print(f"{len(names) - len(failed)} of {len(names)} selftests passed in {time.time() - start:.0f}s")
    return failed


def selftest():
    names = list(NAMES)
    cases = {
        "a tool reaches its own selftest": "migrate" in affected(["tools/migrate.py"], names),
        "a test file reaches its tool": "migrate" in affected(["tools/migrate_test.py"], names),
        "an import reaches the importing tool": "build_wiki_bundle" in affected(["tools/wiki_check.py"], names),
        "a tool change reaches each selftest that copies the tools": set(COPIES) <= set(affected(["tools/licenses.py"], names)),
        "a tool change leaves an unrelated pure selftest out": "rule_ids" not in affected(["tools/licenses.py"], names),
        "a ruleset reaches the rule ids": "rule_ids" in affected(["docs/rulesets/CODE_RULES.md"], names),
        "a wiki page reaches the wiki tools alone": affected(["docs/wiki/README.md"], names) == ["build_wiki_bundle", "check_names", "wiki_check", "wiki_write"],
        "a migration reaches the updater": affected(["tools/migrations/9.0.0.py"], names)[:1] != [] and "setup_update" in affected(["tools/migrations/9.0.0.md"], names),
        "a document reaches the name check alone": affected(["README.md", "docs/IDEAS.md"], names) == ["check_names"],
        "another file reaches no selftest": affected(["LICENSE", "vendor/mermaid.min.js"], names) == [],
        "each name is a tool of the template or absent": all(name in NAMES for name in existing()),
        "the order of the list holds": affected(["tools/_lib.py"], names) == [name for name in names if name in affected(["tools/_lib.py"], names)],
    }
    failed = [title for title, passed in cases.items() if not passed]
    if failed:
        fail("selftests selftest failed:\n" + "\n".join(failed))
    print(f"selftests selftest passed: {len(cases)} checks")


def run(args):
    if args == ["selftest"]:
        return selftest()
    names = existing()
    if args == ["list"]:
        print("\n".join(names))
        return
    jobs = min(8, os.cpu_count() or 2)
    if "--jobs" in args:
        at = args.index("--jobs")
        if at + 1 >= len(args) or not args[at + 1].isdigit():
            fail(USAGE)
        jobs = int(args[at + 1])
        args = args[:at] + args[at + 2:]
    if args[:1] == ["--changed"]:
        if len(args) > 2:
            fail(USAGE)
        files = changed_files(args[1] if len(args) == 2 else "HEAD")
        names = affected(files, names)
        if not names:
            print(f"no selftest for {len(files)} changed files")
            return
    elif args:
        if any(name not in names for name in args):
            fail(USAGE + "\nunknown selftest: " + ", ".join(name for name in args if name not in names))
        names = args
    failed = sweep(names, jobs)
    if failed:
        fail("failed selftests: " + ", ".join(failed))


if __name__ == "__main__":
    main(run)
