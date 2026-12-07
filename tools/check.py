import os
import shlex
import shutil
import subprocess

from tools import build_wiki_bundle, check_encoding, docs_lint, memory_lint, progress, provider, rule_ids
from tools._lib import (
    DRAFT_ONLY,
    PROJECT_FILE,
    ROOT,
    TOOL_COMMIT,
    TOOL_OWNED,
    Fail,
    Problems,
    active_plan,
    active_plans,
    any_match,
    build_env,
    git_dir,
    git_ok,
    in_worktree,
    load_project,
    main,
    open_milestone,
    read,
    run as shell,
    write,
)


def quote(targets):
    if os.name == "nt":
        return subprocess.list2cmdline(targets)
    return " ".join(shlex.quote(target) for target in targets)


def language_errors(files, format_only=False, keys=None):
    if not PROJECT_FILE.exists():
        return []
    errors = []
    for entry in load_project().get("language", []):
        roots = [root.rstrip("/") for root in entry["source"] + entry["tests"]]
        if files is None:
            targets = [root for root in roots if (ROOT / root).exists()]
        else:
            targets = [
                name
                for name in files
                if name.endswith(tuple(entry["extensions"])) and any(name.startswith(root + "/") for root in roots)
            ]
        if not targets:
            continue
        chosen = keys or (("format",) if format_only else ("format", "lint", "comments"))
        for key in (key for key in chosen if key in entry):
            code, output = shell(entry[key].replace("{files}", quote(targets)), env=build_env())
            if code != 0:
                rule = ", the comment rule of docs/CODE_CONVENTIONS.md" if key == "comments" else ""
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
    owned = []
    for name in output.split() if code == 0 else []:
        # a milestone file and a plan file belong to a tool from their first commit on
        draft = any_match(name, DRAFT_ONLY) and git_ok("cat-file", "-e", f"HEAD:{name}")
        if any_match(name, TOOL_OWNED) or draft:
            owned.append(name)
    if not owned:
        return []
    return ["only a tool commits these files, undo the change and use the tool of the file: " + " ".join(owned)]


def touches(files, patterns):
    return files is None or any(any_match(name, patterns) for name in files)


def staged_files():
    code, output = shell(["git", "diff", "--cached", "--name-only", "--diff-filter=ACMR"])
    return [name for name in output.split() if (ROOT / name).is_file()] if code == 0 else []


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


def run(args):
    if args == ["--lint-only"]:
        errors = language_errors(None, keys=("lint",))
        if errors:
            raise Fail("\n\n".join(errors))
        print("lint ok")
        return
    format_only = "--format-only" in args
    # the commit hook lints the staged documents only, so a commit prints no warning of an unchanged document
    staged = "--staged" in args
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
    tree = work_tree_hash() if full else None
    stored = checked_hash() if staged and not documents_only and files is None else None
    checked = stored is not None and stored == staged_hash()
    checks = [] if documents_only or checked else [("lint and format", lambda: (language_errors(files, format_only), []))]
    if checked:
        print(f"skip lint and format: the full check passed on the staged tree {stored[:12]}")
    checks.append(("encoding", lambda: (check_encoding.errors(files), [])))
    checks.append(("docs lint", lambda: docs_lint.lint(documents or None) if documents or not staged else ([], [])))
    if touches(files, rule_ids.RULE_FILES):
        checks.append(("rule ids", lambda: (rule_ids.check_errors(), [])))
    if touches(files, ["docs/MEMORY.md", "docs/memories/**"]):
        checks.append(("memory lint", memory_lint.lint))
    if touches(files, [".agents/**", "AGENTS.md"]):
        checks.append(("provider", lambda: (provider.check_errors(), [])))
    if touches(files, ["docs/wiki/**"]):
        references = not staged or touches(files if files is not None else staged_files(), ["docs/wiki/**"]) or bool(build_wiki_bundle.staged_removals())
        checks.append(("wiki bundle", lambda: (build_wiki_bundle.check_errors(references), [])))
    if touches(files, ["docs/milestones/**", "docs/plans/**"]):
        checks.append(("progress", lambda: (progress.check_errors(), [])))
    if files is None:
        checks.append(("commit order", lambda: (commit_order_errors(), [])))
    if staged:
        checks.append(("tool files", lambda: (owner_errors(), [])))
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
