import ast
import functools
import json
import os
import subprocess
import sys
import tempfile
import time
import tomllib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from tools import selftests_record
from tools._lib import MILESTONES, ROOT, any_match, fail, main, run as shell, write

USAGE = """usage: python -m tools.selftests [--changed [BASE]] [--jobs N] [NAME ...] | list | selftest
  no argument    run each selftest, the suites side by side
  --changed      run only the selftests that the changes since BASE reach, by default since HEAD
  NAME           run the selftests of these tools
A run in the template refreshes tools/selftests.toml when the tool use of its selftests changed."""
# the selftest of each tool; a tool that another selftest runs whole has no entry
NAMES = (
    "agent_report", "architecture", "audit", "benchmark", "build_wiki_bundle", "check", "check_names", "context", "docs_lint", "experiment", "licenses",
    "local_status", "measurements", "migrate", "milestone_create", "plan_close", "pre_write", "progress", "project", "project_takeover", "provider", "reports", "review_yield",
    "routing", "rule_ids", "security", "setup", "setup_finding", "setup_release", "setup_update", "step_close", "team", "test", "wiki_check", "wiki_write", "workers",
    "benchmarks.trials", "benchmarks.run", "benchmarks.series", "benchmarks.tuning",
)
# the suites of a run: one process runs the selftests of a suite one after the other, and the suites run side by side.
# An entry `name:part` runs one part of a selftest, so `--changed` selects a part alone. Each default job has one
# suite, and the suites take about the same time.
SUITES = {
    "runner": ("test", "team"),
    "project": ("project", "experiment", "setup", "licenses", "check_names"),
    "plan review": ("progress:full", "plan_close", "step_close", "security"),
    "takeover": ("project_takeover", "provider"),
    "setup and check": ("check", "setup_update"),
    "plan modes": ("progress:default", "progress:stale", "progress:revert", "progress:deferred", "progress:plan-mode", "progress:plan-mutation", "progress:set-text",
                   "progress:shared", "progress:extensions", "progress:ideas"),
    "wiki and reports": ("wiki_write", "reports", "build_wiki_bundle", "wiki_check", "progress:wiki", "progress:guards"),
    "milestone and context": ("milestone_create", "context", "measurements", "workers", "docs_lint", "agent_report", "progress:units", "benchmarks.tuning", "benchmarks.series",
                              "benchmarks.run", "benchmarks.trials", "setup_finding", "local_status", "audit", "benchmark", "migrate", "routing", "setup_release",
                              "architecture", "pre_write", "review_yield", "rule_ids"),
}
# the arguments of a selftest that is not `selftest`
ARGUMENTS = {"test": ("--selftest",)}
# the selftests that build a project from the files of a folder outside tools/
FIXTURES = [
    (["docs/rulesets/**"], ["rule_ids", "context", "check", "check_names", "project", "docs_lint", "wiki_write"]),
    ([".agents/**", "docs/**", "*.md"], ["check_names"]),
    ([".agents/**", "AGENTS.md"], ["provider", "context", "project", "test"]),
    (["docs/wiki/**", "docs/WIKI_PLAN.md"], ["wiki_check", "build_wiki_bundle", "wiki_write"]),
    (["docs/.ignore"], ["wiki_write", "project", "project_takeover"]),
    (["tools/migrations/**"], ["migrate", "setup_update", "check_names"]),
    (["tools/setup_manifest.toml", ".vale.ini", "tools/vale/**"], ["setup_update", "setup_release", "project_takeover", "check", "docs_lint", "milestone_create"]),
]
# the tool files whose functions each entry of a suite runs, in its own process and in each process that its scenario starts
MAP = ROOT / "tools/selftests.toml"
# the files of the runner itself: each entry runs them, and only a full run proves a change of them
RUNNER = {"selftests", "selftests_record"}


def tool_of(entry):
    return entry.partition(":")[0]


def existing():
    """The selftests of this checkout. A project holds no maintainer tool."""
    return [name for name in NAMES if (ROOT / "tools" / (name.replace(".", "/") + ".py")).is_file()]


def entries(names):
    """The entries of the suites that belong to the named tools, in the order of the suites."""
    return [entry for members in SUITES.values() for entry in members if tool_of(entry) in names]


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


def reach(entry):
    """The files of tools/ that the selftest of a tool loads: the tool, its test file and each import of them."""
    start = f"tools/{tool_of(entry).replace('.', '/')}.py"
    seen, pending = set(), [start, start.removesuffix(".py") + "_test.py"]
    while pending:
        file = pending.pop()
        if file in seen or not (ROOT / file).is_file():
            continue
        seen.add(file)
        pending += imports(ROOT / file)
    return seen


@functools.cache
def recorded():
    if not MAP.is_file():
        return {}
    return {entry: {f"tools/{file}.py" for file in files} for entry, files in tomllib.loads(MAP.read_text(encoding="utf-8")).get("uses", {}).items()}


def uses(entry, record):
    """The files of tools/ whose change runs an entry again: its tool, its test file, each file whose functions it
    runs and each direct import of them. An entry without a record takes each import instead."""
    start = f"tools/{tool_of(entry).replace('.', '/')}.py"
    if entry not in record:
        return reach(entry)
    files = {start, start.removesuffix(".py") + "_test.py"} | record[entry]
    return files | {found for file in files for found in imports(ROOT / file)}


def affected(changed, known, record=None):
    """The entries that a list of changed files reaches. A tool file that no record names reaches each entry whose
    selftest imports it."""
    record = recorded() if record is None else record
    found = set()
    for patterns, tests in FIXTURES:
        if any(any_match(file, patterns) for file in changed):
            found |= set(tests)
    tools = {file for file in changed if file.startswith("tools/") and file.endswith(".py")}
    unknown = tools - set().union(*record.values())
    return [entry for entry in known if tool_of(entry) in found or uses(entry, record) & tools or reach(entry) & unknown]


def changed_files(base):
    code, output = shell(["git", "diff", "--name-only", "--no-renames", base])
    if code:
        fail(f"git diff {base} failed: {output.strip()}")
    code, more = shell(["git", "ls-files", "--others", "--exclude-standard"])
    return sorted({line.strip() for line in (output + "\n" + more).split("\n") if line.strip()})


def log_name(entry):
    return entry.replace(":", "@")


def suite(members):
    """Runs the entries of one suite in this process, one after the other, and prints one line for each. An entry gets
    fresh modules, so no state of a selftest reaches the next one."""
    from tools import fixture

    hook, folder, failed = sys.modules.get("sitecustomize"), os.environ.get(selftests_record.RECORD), 0
    for entry in members:
        name, _, part = entry.partition(":")
        if folder:
            os.environ[selftests_record.RECORD] = str(Path(folder) / log_name(entry))
        start = time.time()
        result = fixture.call(f"tools.{name}", *ARGUMENTS.get(name, ("selftest",)), *([part] if part else []), cwd=ROOT)
        if folder and hasattr(hook, "flush"):
            hook.flush()
        output = (result.stdout + result.stderr).strip()
        last = output.split("\n")[-1] if output else ""
        failed += result.returncode != 0
        print(f"{'ok  ' if result.returncode == 0 else 'FAIL'} {time.time() - start:6.1f}s {entry}" + ("" if result.returncode == 0 else f"\n{output}")
              + (f": {last}" if result.returncode == 0 and "passed" not in last else ""), flush=True)
    if folder:
        os.environ[selftests_record.RECORD] = str(Path(folder) / "-")
    return 1 if failed else 0


def one(title, members, env):
    start = time.time()
    result = subprocess.run([sys.executable, "-B", "-m", "tools.selftests", "suite", *members], cwd=ROOT, env=env, capture_output=True, encoding="utf-8", errors="replace")
    lines = result.stdout.strip().split("\n")
    done = {line.split()[2] for line in lines if line[:5] in ("ok   ", "FAIL ") and len(line.split()) > 2}
    failed = [line.split()[2] for line in lines if line.startswith("FAIL ") and len(line.split()) > 2] + [entry for entry in members if entry not in done]
    return title, failed, (result.stdout + (result.stderr if failed else "")).strip(), time.time() - start


def map_text(found):
    lines = [f"{json.dumps(entry)} = {json.dumps(sorted(found[entry]))}" for members in SUITES.values() for entry in members if entry in found]
    return "# written by a run of python -m tools.selftests in the template\n[uses]\n" + "\n".join(lines) + "\n"


def recording(interpreter=sys, template=None):
    """Whether a run records its tool use: only the template owns the map, and the record needs the monitoring of the
    interpreter."""
    from tools.setup import template_checkout

    return hasattr(interpreter, "monitoring") and (template_checkout() if template is None else template)


def merged(old, found):
    """The map after a run: each entry of the suites keeps its record until a run records it again."""
    return {**{entry: files for entry, files in old.items() if entry in entries(NAMES)}, **found}


def refresh(found):
    """Writes the map when the tool use of an entry changed, so `--changed` selects by the current use, and returns the
    request to commit it."""
    old = {entry: {file.removeprefix("tools/").removesuffix(".py") for file in files} for entry, files in recorded().items()}
    new = merged(old, found)
    if new != old:
        write(MAP, map_text(new))
        changed = sorted(entry for entry in new.keys() | old.keys() if new.get(entry) != old.get(entry))
        return f"tools/selftests.toml changed: commit it. This run recorded another tool use for {', '.join(changed)}"
    return None


def sweep(selected, jobs):
    """Runs the suites side by side and each selected entry of a suite in one process. Prints each result and returns
    the entries that failed. A run that records its tool use refreshes the map without a failure and ends with the
    request to commit it."""
    start, failed, request, record = time.time(), [], None, recording()
    suites = [(title, [entry for entry in members if entry in selected]) for title, members in SUITES.items()]
    suites = [(title, members) for title, members in suites if members]
    parent = MILESTONES / "tmp"
    parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=parent) as folder, ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
        log = Path(folder)
        env = None
        if record:
            write(log / "sitecustomize.py", Path(selftests_record.__file__).read_text(encoding="utf-8"))
            env = {**os.environ, selftests_record.RECORD: str(log), "PYTHONPATH": os.pathsep.join(filter(None, [str(log), os.environ.get("PYTHONPATH")]))}
        for title, bad, output, seconds in pool.map(lambda item: one(*item, env), suites):
            print(f"{output}\nsuite {title}: {seconds:.1f}s", flush=True)
            failed += bad
        if record and not failed:
            found = {entry: (log / log_name(entry)).read_text(encoding="utf-8").split() if (log / log_name(entry)).is_file() else [] for entry in selected}
            request = refresh({entry: {file.removesuffix(".py") for file in files if (ROOT / "tools" / file).is_file()} - RUNNER for entry, files in found.items()})
    print(f"{len(selected) - len(failed)} of {len(selected)} selftests passed in {time.time() - start:.0f}s" + (f"\n{request}" if request else ""))
    return failed


def selftest():
    known = entries(NAMES)
    sample = {entry: {"tools/_lib.py"} for entry in known}
    close = {**sample, "step_close": {"tools/step_close.py"}}
    parts = [entry for entry in known if tool_of(entry) == "progress"]
    cases = {
        "each selftest has a place in the suites and no entry twice": sorted({tool_of(entry) for entry in known}) == sorted(NAMES) and len(known) == len(set(known)),
        "the parts of a selftest cover each part once": not part_errors(),
        "a missing part, a part twice and an unknown part fail a run": len(part_errors({"one": ("progress:wiki", "progress:wiki", "progress:none")})) == len(parts) + 1,
        "a run records its tool use only in the template and with the monitoring of the interpreter": (
            recording(sys, True) == hasattr(sys, "monitoring") and not recording(sys, False) and not recording(object(), True)),
        "a run of some selftests keeps the record of each other entry": merged({parts[0]: {"ideas"}, parts[1]: {"review"}}, {parts[1]: {"test"}}) == {parts[0]: {"ideas"}, parts[1]: {"test"}},
        "an entry that left the suites loses its record": merged({"progress:none": {"ideas"}}, {}) == {},
        "a file whose functions an entry runs reaches it alone": affected(["tools/ideas.py"], known, {**sample, parts[0]: {"tools/ideas.py"}}) == [parts[0]],
        "an import behind another import reaches no selftest that runs none of its functions": "local_status" not in affected(["tools/step_close.py"], known, close) and "tools/step_close.py" in reach("local_status"),
        "a direct import of a file that a selftest runs reaches it": "local_status" in affected(["tools/routing.py"], known, {**sample, "routing": {"tools/routing.py"}}),
        "a tool file that no record names reaches each selftest that imports it": "local_status" in affected(["tools/step_close.py"], known, sample),
        "a selftest without a record takes each import": "local_status" in affected(["tools/step_close.py"], known, {entry: files for entry, files in close.items() if entry != "local_status"}),
        "each record names an entry": all(entry in known for entry in recorded()),
        "a tool reaches its own selftest": "migrate" in affected(["tools/migrate.py"], known),
        "a tool reaches each part of its selftest": set(parts) <= set(affected(["tools/progress.py"], known)),
        "a test file reaches its tool": "migrate" in affected(["tools/migrate_test.py"], known),
        "an import reaches the importing tool": "build_wiki_bundle" in affected(["tools/wiki_check.py"], known),
        "a tool change leaves an unrelated pure selftest out": "rule_ids" not in affected(["tools/licenses.py"], known),
        "a ruleset reaches the rule ids": "rule_ids" in affected(["docs/rulesets/CODE_RULES.md"], known),
        "a wiki page reaches the wiki tools alone": sorted(affected(["docs/wiki/README.md"], known)) == ["build_wiki_bundle", "check_names", "wiki_check", "wiki_write"],
        "a migration reaches the updater": "setup_update" in affected(["tools/migrations/9.0.0.md"], known),
        "a document reaches the name check alone": affected(["README.md", "docs/IDEAS.md"], known) == ["check_names"],
        "another file reaches no selftest": affected(["LICENSE", "vendor/mermaid.min.js"], known) == [],
        "each name is a tool of the template or absent": all(name in NAMES for name in existing()),
        "the order of the suites holds": affected(["tools/_lib.py"], known) == [entry for entry in known if entry in affected(["tools/_lib.py"], known)],
    }
    failed = [title for title, passed in cases.items() if not passed]
    if failed:
        fail("selftests selftest failed:\n" + "\n".join(failed))
    print(f"selftests selftest passed: {len(cases)} checks")


def part_errors(suites=SUITES):
    """The parts of the progress selftest that the suites miss, hold twice or do not know. A part without an entry
    would never run."""
    from tools.recovery_test import MODES

    known = (*MODES, "units")
    found = [entry.partition(":")[2] for members in suites.values() for entry in members if tool_of(entry) == "progress"]
    return [f"tools/selftests.py: SUITES must hold the part progress:{part} once" for part in sorted({*known, *found}) if found.count(part) != 1 or part not in known]


def run(args):
    if args == ["selftest"]:
        return selftest()
    if args[:1] == ["suite"]:
        return suite(args[1:])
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
    selected = entries(names)
    if args[:1] == ["--changed"]:
        if len(args) > 2:
            fail(USAGE)
        files = changed_files(args[1] if len(args) == 2 else "HEAD")
        selected = affected(files, selected)
        if not selected:
            print(f"no selftest for {len(files)} changed files")
            return
    elif args:
        if any(name not in names for name in args):
            fail(USAGE + "\nunknown selftest: " + ", ".join(name for name in args if name not in names))
        selected = entries(args)
    errors = part_errors()
    if errors:
        fail("\n".join(errors))
    failed = sweep(selected, jobs)
    if failed:
        fail("failed selftests: " + ", ".join(failed))


if __name__ == "__main__":
    main(run)
