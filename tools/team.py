"""Work of a lead agent that no plan binds. A team work gets the branch team/NAME and the worktree .worktrees/team-NAME
from HEAD. The close merges it into the current branch after the checks on the merged tree. The drop deletes it."""

import re
import sys
import tempfile
from pathlib import Path

from tools._lib import TOOL_COMMIT, Fail, dirty_files, fail, in_worktree, main, main_root, run as shell

NAME = r"[a-z][a-z0-9-]{0,39}"
USAGE = "usage: python -m tools.team open NAME | close NAME | drop NAME | list | selftest"


def place(home, name):
    """The branch and the worktree of a team work."""
    if not re.fullmatch(NAME, name):
        fail(f"{name} is no team name: use a lowercase letter, then lowercase letters, digits or hyphens, at most 40 characters")
    return f"team/{name}", home / ".worktrees" / f"team-{name}"


def git(home, *args, check=True, tool=False):
    """Runs Git in `home`. A tool commit sets the tool variable, so the commit check accepts the files of the tool."""
    code, output = shell(["git", *args], cwd=home, env={TOOL_COMMIT: "1"} if tool else None)
    if check and code != 0:
        fail(f"git {' '.join(args)} failed:\n{output.strip()}")
    return code, output.strip()


def current(home):
    code, output = git(home, "branch", "--show-current")
    if not output:
        fail("detached HEAD: check out a branch")
    return output


def exists(home, name):
    return git(home, "rev-parse", "--verify", "--quiet", f"refs/heads/{name}", check=False)[0] == 0


def ahead(home, name):
    """The number of commits of the team branch that the current branch lacks."""
    return int(git(home, "rev-list", "--count", f"{current(home)}..{name}")[1])


def require_clean(home):
    if dirty_files(home):
        fail("the work tree of the main repository is not clean: commit or undo each change first")


def opened(home):
    """The open team works as (name, path, branch) in the order of Git."""
    found, path = [], None
    for line in git(home, "worktree", "list", "--porcelain")[1].splitlines() + [""]:
        if line.startswith("worktree "):
            path = Path(line[len("worktree "):])
        elif line.startswith("branch refs/heads/team/") and path:
            found.append((line[len("branch refs/heads/team/"):], path, line[len("branch refs/heads/"):]))
    return found


def open_work(home, name):
    """Creates the branch and the worktree from HEAD. A second call changes nothing."""
    branch, path = place(home, name)
    require_clean(home)
    if not exists(home, branch):
        git(home, "branch", branch, "HEAD")
    if not path.exists():
        git(home, "worktree", "add", str(path), branch)
    print(f"team worktree: {path}")


def remove(home, name):
    """Deletes the worktree and the branch."""
    branch, path = place(home, name)
    if path.exists():
        code, output = shell(["git", "worktree", "remove", "--force", str(path)], cwd=home)
        if code != 0:
            fail(f"the team worktree {path} is in use, close the programs there:\n{output}")
    git(home, "worktree", "prune")
    if exists(home, branch):
        git(home, "branch", "-D", branch)


def drop(home, name):
    """Deletes the worktree and the branch without a merge."""
    remove(home, name)
    print(f"team work {name} dropped")


def checks(path):
    """The checks on the merged tree: the full check, and the whole suite when the project has tools/project.toml.
    Returns the output of the first failure, or None."""
    commands = [[sys.executable, "-m", "tools.check"]]
    if (path / "tools" / "project.toml").exists():
        commands.append([sys.executable, "-m", "tools.test"])
    for command in commands:
        code, output = shell(command, cwd=path)
        if code != 0:
            return f"python {' '.join(command[1:])} failed in {path}:\n{output.strip()}"
    return None


def catch_up(home, name, path):
    """Merges the current branch into the team branch inside the team worktree. A conflict stops the close."""
    target = current(home)
    if git(path, "merge-base", "--is-ancestor", target, name, check=False)[0] == 0:
        return
    code, output = git(path, "merge", "--no-edit", "-m", f"Merge {target} into {name}", target, check=False, tool=True)
    if code != 0:
        git(path, "merge", "--abort", check=False)
        fail(f"the merge of {target} into {name} has a conflict:\n{output}\nMerge {target} in {path}, resolve the conflict, commit and run close again")


def close(home, name, run_checks=checks):
    """Merges the team work into the current branch after the checks, then deletes it."""
    branch, path = place(home, name)
    require_clean(home)
    if not exists(home, branch):
        fail(f"no team work {name}")
    if path.exists() and dirty_files(path):
        fail(f"the team worktree {path} has uncommitted changes: commit or undo them first")
    if ahead(home, branch) == 0:
        remove(home, name)
        print(f"team work {name} removed: it held no commit to merge")
        return
    if not path.exists():
        fail(f"the team worktree {path} is missing")
    catch_up(home, branch, path)
    failure = run_checks(path)
    if failure:
        fail(f"team close stopped before the merge:\n{failure}")
    git(home, "merge", "--no-ff", "-m", f"Team work merged: {name}", branch, tool=True)
    remove(home, name)
    print(f"team work {name} merged")


def show(home):
    """Prints one line for each open team work."""
    works = opened(home)
    if not works:
        print("no team work")
    for name, path, branch in works:
        state = "dirty" if dirty_files(path) else "clean"
        print(f"{name} {path} {ahead(home, branch)} ahead {state}")


def selftest():
    """Runs each command on a temporary repository, with a replaced check."""
    errors = []
    with tempfile.TemporaryDirectory() as folder:
        home = Path(folder).resolve() / "home"
        home.mkdir()
        base = ["-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]

        def git_(where, *args):
            return git(where, *base, *args)[1]

        def save(where, name, text, title):
            (where / name).write_text(text, encoding="utf-8", newline="\n")
            git_(where, "add", "-A")
            git_(where, "commit", "-qm", title)

        def refused(title, function, *args, text="", **options):
            try:
                function(*args, **options)
            except Fail as error:
                if text not in str(error):
                    errors.append(f"{title}: wrong message: {error}")
                return
            errors.append(f"{title}: no refusal")

        def merging(where):
            return git(where, "rev-parse", "-q", "--verify", "MERGE_HEAD", check=False)[0] == 0

        git_(home, "init", "-q", "-b", "main")
        (home / ".gitignore").write_text(".worktrees/\n", encoding="utf-8", newline="\n")
        save(home, "a.txt", "one\n", "start")
        path = home / ".worktrees" / "team-demo"
        open_work(home, "demo")
        open_work(home, "demo")
        if not path.is_dir() or [name for name, *_ in opened(home)] != ["demo"]:
            errors.append("open twice: one branch and one worktree expected")
        for bad in ("Demo", "1x", "a b", "a" * 41, "", "../x"):
            refused(f"the name {bad!r}", open_work, home, bad, text="no team name")
        save(path, "b.txt", "two\n", "team change")
        (path / "c.txt").write_text("x\n", encoding="utf-8")
        refused("close with a dirty worktree", close, home, "demo", text="uncommitted", run_checks=lambda p: None)
        (path / "c.txt").unlink()
        (home / "loose.txt").write_text("x\n", encoding="utf-8")
        refused("close with a dirty main repository", close, home, "demo", text="not clean", run_checks=lambda p: None)
        (home / "loose.txt").unlink()
        refused("a failing check", close, home, "demo", text="stopped before the merge", run_checks=lambda p: "check failed")
        if (home / "b.txt").exists() or not path.exists():
            errors.append("a failing check must leave the merge undone and the worktree in place")
        save(home, "d.txt", "main\n", "main change")
        close(home, "demo", run_checks=lambda p: None)
        subject = git_(home, "log", "-1", "--format=%s")
        if subject != "Team work merged: demo" or not (home / "b.txt").exists() or not (home / "d.txt").exists():
            errors.append(f"close must merge the team work with its subject, got {subject!r}")
        if path.exists() or exists(home, "team/demo"):
            errors.append("close must remove the worktree and the branch")
        open_work(home, "idle")
        close(home, "idle", run_checks=lambda p: 1 / 0)
        if (home / ".worktrees" / "team-idle").exists() or exists(home, "team/idle"):
            errors.append("close without a commit must delete the worktree and the branch")
        open_work(home, "clash")
        clash = home / ".worktrees" / "team-clash"
        save(clash, "a.txt", "team\n", "team edit")
        save(home, "a.txt", "main\n", "main edit")
        before = git_(home, "rev-parse", "HEAD")
        refused("a conflict", close, home, "clash", text="resolve the conflict", run_checks=lambda p: None)
        if merging(home) or merging(clash) or git_(home, "rev-parse", "HEAD") != before or dirty_files(clash) or dirty_files(home):
            errors.append("a conflict must leave both checkouts without a merge in progress")
        show(home)
        drop(home, "clash")
        if clash.exists() or exists(home, "team/clash"):
            errors.append("drop must remove the worktree and the branch")
        refused("close of an unknown work", close, home, "clash", text="no team work")
        show(home)
    if errors:
        fail("team selftest failed:\n" + "\n".join(errors))
    print("team selftest passed")


def run(args):
    if args == ["selftest"]:
        return selftest()
    if args == ["list"]:
        return show(main_root())
    if len(args) == 2 and args[0] in ("open", "close", "drop"):
        if in_worktree():
            fail(f"run this command in the main repository: {main_root()}")
        function = {"open": open_work, "close": close, "drop": drop}[args[0]]
        return function(main_root(), args[1])
    fail(USAGE)


if __name__ == "__main__":
    main(run)
