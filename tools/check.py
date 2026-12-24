import os
import re
import shlex
import shutil
import subprocess

from tools import approve, architecture, build_wiki_bundle, check_encoding, check_names, docs_lint, experiment, memory_lint, migrate, progress, provider, rule_ids, wiki_write
from tools._lib import (
    DRAFT_ONLY,
    PROJECT_FILE,
    ROOT,
    STEP_EVIDENCE,
    TOOL_COMMIT,
    TOOL_OWNED,
    Fail,
    Problems,
    active_plan,
    active_plans,
    any_match,
    branch,
    build_env,
    git,
    git_dir,
    git_ok,
    glob_match,
    in_worktree,
    lifted_files,
    load_project,
    main,
    merging,
    open_milestone,
    read,
    run as shell,
    setup_changes,
    setup_patterns,
    today,
    tool_git,
    tree_files,
    write,
)
from tools.inherited import History
from tools.setup import template_checkout


def quote(targets):
    if os.name == "nt":
        return subprocess.list2cmdline(targets)
    return " ".join(shlex.quote(target) for target in targets)


def language_errors(files, history, format_only=False, keys=None):
    if not PROJECT_FILE.exists():
        return []
    errors = []
    for entry in load_project().get("language", []):
        roots = [root.rstrip("/") for root in entry["source"] + entry["tests"]]
        prefixes = tuple(root + "/" for root in roots)

        def matches(name):
            return name.startswith(prefixes) and name.endswith(tuple(entry["extensions"]))

        def inherited(line):
            match = re.fullmatch(r"style: ([^:]+):([1-9]\d{0,8}): .+", line)
            if not match:
                return False
            name = match[1].replace("\\", "/")
            return matches(name) and matches(history.origin(name, int(match[2])) or "")

        if files is None:
            targets = [root for root in roots if (ROOT / root).exists()]
        else:
            targets = [name for name in files if matches(name)]
        if not targets:
            continue
        chosen = keys or (("format",) if format_only else ("format", "lint", "comments"))
        for key in (key for key in chosen if key in entry):
            code, output = shell(entry[key].replace("{files}", quote(targets)), env=build_env())
            if code == 1 and output.strip():
                output = "\n".join(line for line in output.split("\n") if not inherited(line))
                if not output.strip():
                    continue
            if code != 0:
                rule = ", the comment rule of docs/rulesets/CODE_RULES.md" if key == "comments" else ""
                errors.append(f"{entry['name']} {key}{rule}:\n{output.rstrip()}")
    return errors


def commit_order_errors():
    if not PROJECT_FILE.exists():
        return []
    code, output = shell(["git", "diff", "--cached", "--name-only"])
    staged = output.split()
    roots = [root.rstrip("/") + "/" for entry in load_project().get("language", []) for root in entry["source"] + entry["tests"]]
    if code != 0 or not any(name.startswith(tuple(roots)) for name in staged):
        return []
    if os.environ.get(TOOL_COMMIT):
        return []
    try:
        plan = active_plan()
        waiting = active_plans()
    except Fail:
        return []
    if not in_worktree() and waiting:
        return ["a source or test change belongs to a step: make it in the worktree of its plan"]
    if not plan or any(row["State"] == "in progress" for row in plan["progress"]):
        return []
    last = Problems(plan).last(("step started", "plan reviewed"))
    if last and last["type"] == "plan reviewed":
        return []
    milestone = open_milestone()
    step = progress.next_step(plan, milestone) if milestone else None
    return [f"start the step first: python -m tools.step_close start {step or '<step>'}"]


def owner_errors():
    """The staged files that only a tool commits. A tool sets the variable `TOOL_COMMIT` for its own commit."""
    if os.environ.get(TOOL_COMMIT):
        return []
    code, output = shell(["git", "diff", "--cached", "--name-only"])
    names = output.split() if code == 0 else []
    owned, errors = [], []
    # an approved edit opens its files for this one commit, and the commit check validates them
    target, lifted = lifted_files() if any(any_match(name, TOOL_OWNED + DRAFT_ONLY) for name in names) else (None, [])
    if any(name in lifted for name in names):
        errors += approve.edit_errors(target)
    for name in names:
        if name in lifted:
            continue
        # a milestone file and a plan file belong to a tool from their first commit on
        draft = any_match(name, DRAFT_ONLY) and git_ok("cat-file", "-e", f"HEAD:{name}")
        if any_match(name, TOOL_OWNED) or draft:
            owned.append(name)
    if not owned:
        return errors
    evidence = [name for name in owned if glob_match(name, STEP_EVIDENCE)]
    errors += [f"the step tool commits the evidence of a step, unstage it with git restore --staged: {' '.join(evidence)}"] if evidence else []
    owned = [name for name in owned if name not in evidence]
    return errors + (["only a tool commits these files, undo the change and use the tool of the file: " + " ".join(owned)] if owned else [])


def setup_path_errors():
    """The staged setup paths of a commit on a plan branch. A sync merge brings the setup of the milestone branch in."""
    if not branch().startswith("plan/") or merging():
        return []
    code, output = shell(["git", "diff", "--cached", "--name-only"])
    touched = setup_changes(output.split()) if code == 0 else []
    if not touched:
        return []
    return [f"a plan never changes a setup path, undo the change and add a row with the prefix Setup: to extensions.md: {' '.join(touched)}"]


# the calls of a common language that create a file or a folder in the temporary folder of the system
TEMP_CALLS = {
    (".py",): r"\btempfile\.(?:mkdtemp|mkstemp|TemporaryDirectory|NamedTemporaryFile|TemporaryFile|gettempdir)\((?![^\n]*\bdir=)",
    (".js", ".mjs", ".cjs", ".ts", ".tsx"): r"\btmpdir\(\)",
    (".sh", ".bash"): r"\bmktemp\b(?![^\n]*(?:\s-p\s|--tmpdir=))|\$\{?TMPDIR\b|(?<![\w.])/tmp/",
    (".ps1",): r"GetTempPath|GetTempFileName|\$env:TE?MP\b",
    (".rs",): r"\btemp_dir\(\)|\btempdir\(\)|\bNamedTempFile::new\(\)",
    (".go",): r"\bos\.TempDir\(\)|\bos\.(?:MkdirTemp|CreateTemp)\(\"\"",
    (".cs",): r"\bPath\.GetTemp(?:Path|FileName)\(",
    (".c", ".cc", ".cpp", ".h", ".hpp"): r"\btemp_directory_path\(|\btmpnam\(",
}


def temp_lines(name, text):
    """The lines of a file that call the temporary folder of the system without a base folder."""
    pattern = next((pattern for extensions, pattern in TEMP_CALLS.items() if name.endswith(extensions)), None)
    return [number for number, line in enumerate(text.split("\n"), 1) if pattern and re.search(pattern, line)]


def temp_scope(project):
    """The test for a script or a test of the project: a file of a test folder or of the folder of `project_tools`,
    and a shell script outside the source folders. A product file is none."""
    def roots(key):
        return tuple(root.strip("/") + "/" for entry in project.get("language", []) for root in entry.get(key, []))

    own = roots("tests") + ((project["project_tools"].strip("/") + "/",) if project.get("project_tools") else ())
    source = roots("source")
    return lambda name: name.startswith(own) or (name.endswith((".sh", ".bash", ".ps1")) and not name.startswith(source))


def temp_errors(files):
    """The scripts and tests of the project that write to the temporary folder of the system. The setup paths and the
    files of the binding `system_temp_files` stay out."""
    if not PROJECT_FILE.exists():
        return []
    project = load_project()
    exempt, scoped = setup_patterns() + project.get("system_temp_files", []), temp_scope(project)
    extensions = tuple(extension for group in TEMP_CALLS for extension in group)
    found = []
    for name in tree_files() if files is None else files:
        if name.endswith(extensions) and scoped(name) and not any_match(name, exempt):
            found += [f"{name}:{number}: the temporary folder of the system. Pass a tmp folder of the repository as the base folder and delete the files of the run, or name the file in system_temp_files (D1512)"
                      for number in temp_lines(name, (ROOT / name).read_text(encoding="utf-8", errors="replace"))]
    return found


def touches(files, patterns):
    return files is None or any(any_match(name, patterns) for name in files)


def staged_files():
    output = git("diff", "--cached", "--name-only", "--diff-filter=ACMRT", "-z")
    return [name for name in output.split("\0") if name]


CHECKED_TREE = "setup-checked-tree"


def work_tree_hash():
    """The tree hash of the work tree with its untracked files that git does not ignore. A copy of the index takes
    them, so the index of the commit stays as it is."""
    index = git_dir() / "setup-check-index"
    if (git_dir() / "index").is_file():
        shutil.copyfile(git_dir() / "index", index)
    env = {"GIT_INDEX_FILE": str(index)}
    try:
        code, _ = shell(["git", "add", "-A"], env=env)
        found, output = shell(["git", "write-tree"], env=env)
    finally:
        index.unlink(missing_ok=True)
    return output.strip() if code == 0 and found == 0 else None


def staged_hash():
    code, output = shell(["git", "write-tree"])
    return output.strip() if code == 0 else None


def checked_hash():
    path = git_dir() / CHECKED_TREE
    return read(path).strip() if path.is_file() else None


def markdown_only():
    code, output = shell(["git", "diff", "--cached", "--name-only"])
    names = output.splitlines() if code == 0 else []
    return bool(names) and all(name.endswith(".md") for name in names)


SIZE_GROUPS = [
    ("rulesets", ["docs/rulesets/*.md", "docs/ARCHITECTURE.md", "AGENTS.md"]),
    ("skills", [".agents/skills/**"]),
    ("agents", [".agents/source/agents/*.md"]),
    ("tools", ["tools/**"]),
]


def wiki_bundle(references):
    def run():
        warnings = []
        deferred = references and wiki_write.step_open()
        errors = build_wiki_bundle.check_errors(references and not deferred, warnings)
        count = len(build_wiki_bundle.stale()) if deferred else 0
        if count:
            warnings.append(f"{count} stale wiki citations: the wiki update of the plan close lists and repairs them (D2455)")
        if any("(D2414)" in error for error in errors) and wiki_write.repairable():
            errors.append(wiki_write.REPAIR_HINT)
        return errors, warnings
    return run


def group_sizes(sizes, groups=SIZE_GROUPS):
    """The bytes of each group of the setup in `sizes`, a map of a path to its size."""
    return {name: sum(size for path, size in sizes.items() if any_match(path, globs)) for name, globs in groups}


def size_items(sizes):
    """The bytes of each ruleset file, skill folder and agent definition in `sizes`, then the sum of each group."""
    items = {}
    for path, size in sorted(sizes.items()):
        if any_match(path, SIZE_GROUPS[0][1] + SIZE_GROUPS[2][1]):
            items[path] = size
        elif any_match(path, SIZE_GROUPS[1][1]):
            folder = "/".join(path.split("/")[:3])
            items[folder] = items.get(folder, 0) + size
    items.update({f"group {name}": size for name, size in group_sizes(sizes).items()})
    return items


def work_tree_sizes():
    return {name: (ROOT / name).stat().st_size for name in tree_files() if (ROOT / name).is_file()}


def commit_sizes(ref):
    """The size of each file of the commit `ref`, from its tree."""
    code, output = shell(["git", "ls-tree", "-r", "-l", "-z", ref])
    if code != 0:
        raise Fail(f"git ls-tree {ref} failed:\n{output.strip()}")
    sizes = {}
    for line in output.split("\0"):
        meta, _, path = line.partition("\t")
        parts = meta.split()
        if len(parts) == 4 and parts[1] == "blob":
            sizes[path] = int(parts[3])
    return sizes


def size_lines(items, previous, changed_only=False):
    """One line per item with its difference against `previous`, and one line per item that is gone. `changed_only`
    leaves out each item whose bytes stay the same."""
    lines = []
    for name, size in items.items():
        if name not in previous:
            change = " (new)" if previous else ""
        else:
            delta = size - previous[name]
            if changed_only and not delta:
                continue
            share = f", {delta / previous[name]:+.1%}" if previous[name] else ""
            change = f" ({delta:+d}{share})" if delta else ""
        lines.append(f"{name}: {size} bytes{change}")
    return lines + [f"{name}: gone" for name in previous if name not in items]


def size_report(ref=None, since=None):
    sizes = commit_sizes(ref) if ref else work_tree_sizes()
    before = commit_sizes(since) if since else {}
    previous = size_items(before) if since is not None else {}
    lines = size_lines(size_items(sizes), previous, changed_only=since is not None)
    if template_checkout():
        from tools.setup_growth import summary

        header = summary(ref, sizes, since, before)
    else:
        header = [f"Setup sizes since {since}:"] if since else []
    return "\n".join(header + (lines or ["no size change"]))


def print_sizes(args):
    options = {}
    while args:
        if args[0] not in ("--since", "--ref") or len(args) < 2:
            raise Fail("usage: python -m tools.check sizes [--since <commit>] [--ref <commit>]")
        options[args[0]] = args[1]
        args = args[2:]
    print(size_report(options.get("--ref"), options.get("--since")))


def selftest():
    groups = group_sizes({"docs/rulesets/A_RULES.md": 3, ".agents/skills/a/SKILL.md": 5, ".agents/skills/a/B.md": 2, "src/a.rs": 9})
    if groups != {"rulesets": 3, "skills": 7, "agents": 0, "tools": 0}:
        raise Fail(f"check selftest failed: the size groups are {groups}")
    sizes = {"docs/rulesets/A_RULES.md": 900000, ".agents/skills/a/SKILL.md": 5, ".agents/skills/a/B.md": 2, ".agents/source/agents/r.md": 4}
    items = size_items(sizes)
    previous = {**items, ".agents/source/agents/r.md": 3, "gone.md": 1}
    del previous[".agents/skills/a"]
    changed = size_lines(items, previous, changed_only=True)
    cases = [
        ("the items of a skill folder and the groups", items[".agents/skills/a"] == 7 and items["group rulesets"] == 900000),
        ("a grown item shows its difference", ".agents/source/agents/r.md: 4 bytes (+1, +33.3%)" in changed),
        ("a new item", ".agents/skills/a: 7 bytes (new)" in changed),
        ("a gone item", "gone.md: gone" in changed),
        ("an unchanged item prints no line", not any(line.startswith("docs/rulesets/A_RULES.md") for line in changed)),
        ("a large file prints a line", "docs/rulesets/A_RULES.md: 900000 bytes" in size_lines(items, {})),
    ]
    samples = [
        ("run.py", "import tempfile\nwith tempfile.TemporaryDirectory() as folder:\n    pass\nopen(tempfile.mkstemp(dir=base)[1])\n", [2]),
        ("run.py", "folder = tempfile.mkdtemp(prefix='run', dir=ROOT / 'docs/milestones/tmp')\n", []),
        ("run.test.ts", "const base = join(os.tmpdir(), 'run');\nconst kept = join(root, 'tmp');\n", [1]),
        ("run.sh", "work=$(mktemp -d)\nkept=$(mktemp -d -p docs/milestones/tmp)\nls > /tmp/list\n", [1, 3]),
        ("run.ps1", "$folder = [System.IO.Path]::GetTempPath()\n", [1]),
        ("run.rs", "let base = std::env::temp_dir();\nlet kept = tempfile::tempdir_in(root)?;\n", [1]),
        ("run.go", 'base, _ := os.MkdirTemp("", "run")\nkept, _ := os.MkdirTemp(root, "run")\n', [1]),
        ("notes.txt", "tempfile.mkdtemp()\n", []),
    ]
    cases += [(f"the temporary folder calls of {name}: {text!r}", temp_lines(name, text) == wanted) for name, text, wanted in samples]
    scoped = temp_scope({"project_tools": "utilities", "language": [{"source": ["src", "deploy"], "tests": ["tests", "src/tests"]}]})
    wanted = {"tests/run_test.py": True, "src/tests/run.test.ts": True, "utilities/build.py": True, "scripts/run.sh": True, "src/app.ts": False, "deploy/entry.sh": False, "notes/run.py": False}
    cases.append(("the scripts and tests of the temporary folder check", {name: scoped(name) for name in wanted} == wanted))
    failures = [title for title, passed in cases if not passed]
    if failures:
        raise Fail("check selftest failed:\n" + "\n".join(failures))
    print(f"check selftest passed: {len(cases)} cases")
    from tools import check_test

    check_test.selftest()
    if template_checkout():
        from tools import setup_growth_test

        setup_growth_test.selftest()


def run(args):
    if args == ["selftest"]:
        return selftest()
    if args[:1] == ["--commit-message"]:
        if template_checkout():
            from tools.setup_growth import record

            record(args[1:], size_report)
        return
    if args[:1] == ["sizes"]:
        return print_sizes(args[1:])
    history = History()
    if args == ["--lint-only"]:
        errors = language_errors(None, history, keys=("lint",))
        if errors:
            raise Fail("\n\n".join(errors))
        print("lint ok")
        return
    format_only = "--format-only" in args
    # the commit hook lints the staged documents only, so a commit prints no warning of an unchanged document
    staged = "--staged" in args
    if staged and history.revision:
        partial = set(staged_files()).intersection(git("diff", "--no-renames", "--name-only", "-z").split("\0"))
        if partial:
            raise Fail("cannot verify staged lines with unstaged edits in " + ", ".join(sorted(partial)))
    args = [name for name in args if name not in ("--format-only", "--staged")]
    files = None
    if args:
        files = [os.path.relpath(os.path.abspath(name), ROOT).replace("\\", "/") for name in args]
        files = [name for name in files if (ROOT / name).is_file()]
    documents_only = staged and files is None and markdown_only()
    if documents_only:
        files = staged_files()
    documents = [name for name in staged_files() if name.endswith(".md")] if staged and files is None else files
    full = not staged and files is None and not format_only
    tree = work_tree_hash() if full and not history.revision else None
    stored = checked_hash() if staged and not documents_only and files is None and not history.revision else None
    checked = stored is not None and stored == staged_hash()
    checks = [] if documents_only or checked else [("lint and format", lambda: (language_errors(files, history, format_only), []))]
    if checked:
        print(f"skip lint and format: the full check passed on the staged tree {stored[:12]}")
    checks.append(("encoding", lambda: (check_encoding.errors(files, history), [])))
    checks.append(("names", lambda: check_names.check(files, history)))
    checks.append(("docs lint", lambda: docs_lint.lint(documents or None, history) if documents or not staged else ([], [])))
    if touches(files, rule_ids.RULE_FILES):
        checks.append(("rule ids", lambda: (rule_ids.check_errors(template_checkout()), [])))
    if touches(files, ["docs/ARCHITECTURE.md"]):
        checks.append(("architecture", lambda: (architecture.check_errors(), [])))
    if touches(files, ["docs/MEMORY.md", "docs/memories/**"]):
        checks.append(("memory lint", memory_lint.lint))
    if touches(files, [".agents/**", "AGENTS.md"]):
        checks.append(("provider", lambda: (provider.check_errors(), [])))
    if touches(files, ["docs/wiki/**", "docs/WIKI_PLAN.md", "docs/rulesets/PROJECT_RULES.md"]) or (documents_only and not git_ok("diff", "--cached", "--quiet", "--", "docs/wiki")):
        references = not staged or touches(files if files is not None else staged_files(), ["docs/wiki/**"]) or bool(build_wiki_bundle.staged_removals())
        checks.append(("wiki bundle", wiki_bundle(references)))
    if touches(files, ["docs/milestones/**", "docs/plans/**"]):
        checks.append(("progress", lambda: (progress.check_errors(), [])))
    if touches(files, ["tools/migrations/**"]):
        checks.append(("migrations", lambda: (migrate.lint_errors(), [])))
    checks.append(("temporary folders", lambda: (temp_errors(files), [])))
    checks.append(("experiments", lambda: (experiment.check_errors(files), [])))
    if files is None:
        checks.append(("commit order", lambda: (commit_order_errors(), [])))
    if staged:
        checks.append(("tool files", lambda: (owner_errors(), [])))
        checks.append(("setup paths", lambda: (setup_path_errors(), [])))
        checks.append(("wiki window", lambda: (wiki_write.commit_errors(), [])))
    if full:
        checks.append(("wiki search", lambda: (wiki_write.ignore_errors(), [])))
    failed = False
    for name, function in checks:
        try:
            errors, warnings = function()
        except Fail as error:
            errors, warnings = [str(error)], []
        for line in warnings:
            print(f"warning: {line}")
        if errors:
            failed = True
            print(f"FAIL {name}")
            print("\n".join(errors))
        else:
            print(f"ok {name}")
    if tree and not failed and work_tree_hash() == tree:
        write(git_dir() / CHECKED_TREE, tree + "\n")
    return 1 if failed else 0


if __name__ == "__main__":
    main(run)
