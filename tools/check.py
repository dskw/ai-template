import os
import re
import shlex
import shutil
import subprocess
import tomllib

from tools import approve, architecture, build_wiki_bundle, check_encoding, docs_lint, experiment, memory_lint, migrate, progress, provider, rule_ids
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


BUDGETS = "tools/budgets.toml"
# the files that instruct an agent; the project writes its own rules file
INSTRUCTIONS = ["AGENTS.md", "docs/rulesets/*.md", ".agents/skills/**/*.md", ".agents/source/agents/*.md", ".agents/cases/*.md", "tools/**/*.md"]
PROJECT_RULES = "docs/rulesets/PROJECT_RULES.md"


def wiki_bundle(references):
    def run():
        warnings = []
        return build_wiki_bundle.check_errors(references, warnings), warnings
    return run


def budget_errors(sizes, budgets, template):
    """Each instruction file above its byte budget. In the template also each instruction file that the list does
    not name and each entry without a file. A key of `budgets` is a path or a glob."""
    errors, used = [], set()
    for name, size in sorted(sizes.items()):
        if not any_match(name, INSTRUCTIONS) or name == PROJECT_RULES:
            continue
        key = name if name in budgets else next((key for key in budgets if glob_match(name, key)), None)
        if key is None:
            if template:
                errors.append(f"{name}: no instruction file without an entry in {BUDGETS}")
            continue
        used.add(key)
        if size > budgets[key]:
            errors.append(f"{name}: {size} bytes exceed the budget of {budgets[key]}. Shorten the file, or raise the budget in a change of its own")
    if template:
        errors += [f"{BUDGETS}: {key} names no file" for key in sorted(budgets.keys() - used)]
    return errors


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
        ("a file above its budget fails", any("exceed the budget of 6" in line for line in budget_errors(sizes, {".agents/skills/**/*.md": 6, "docs/rulesets/A_RULES.md": 6}, False))),
        ("a file at its budget passes", not budget_errors(sizes, {"docs/rulesets/A_RULES.md": 900000, ".agents/skills/**/*.md": 5, ".agents/source/agents/r.md": 4}, True)),
        ("a new instruction file fails in the template", budget_errors(sizes, {".agents/skills/**/*.md": 5, ".agents/source/agents/r.md": 4}, True)
         == ["docs/rulesets/A_RULES.md: no instruction file without an entry in tools/budgets.toml"]),
        ("a project passes a file without a budget", not budget_errors(sizes, {}, False)),
        ("an entry without a file fails in the template", "tools/GONE.md names no file" in " ".join(budget_errors({}, {"tools/GONE.md": 1}, True))),
        ("the rules file of the project has no budget", not budget_errors({PROJECT_RULES: 9}, {}, True)),
    ]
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
    checks.append(("experiments", lambda: (experiment.check_errors(files), [])))
    if (files is None or documents_only) and template_checkout() and (ROOT / BUDGETS).is_file():
        checks.append(("budgets", lambda: (budget_errors(work_tree_sizes(), tomllib.loads(read(ROOT / BUDGETS)), template_checkout()), [])))
    if files is None:
        checks.append(("commit order", lambda: (commit_order_errors(), [])))
    if staged:
        checks.append(("tool files", lambda: (owner_errors(), [])))
        checks.append(("setup paths", lambda: (setup_path_errors(), [])))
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
