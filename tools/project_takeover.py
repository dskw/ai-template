import argparse
import hashlib
import json
import os
import subprocess
from pathlib import Path

from tools._lib import ROOT, fail, main
from tools.setup_archive import LOCK, MANIFEST, load_zip, lock, manifest, owner, validate_path
from tools.setup_update import BINDINGS, PROVIDERS, generated, local, replace

TAG = "refs/tags/template-takeover"


def repository(root, parent=None):
    options = ["--no-optional-locks", "--no-replace-objects", "-c", f"core.hooksPath={os.devnull}", "-c", "core.fsmonitor="]
    env = {key: value for key, value in os.environ.items() if not key.upper().startswith("GIT_")}
    env.update(GIT_ALLOW_PROTOCOL="", GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0")

    def git(*args, raw=False, data=None):
        result = subprocess.run(["git", "-C", root, *options, *args], env=env, input=data, capture_output=True)
        if result.returncode and not (result.returncode == 1 and args[0] == "check-ignore"):
            fail(f"cannot inspect {root} with git {args[0]}")
        return result.stdout if raw else result.stdout.decode("utf-8").rstrip("\n")

    admin = root / ".git"
    if (parent is None and not admin.is_dir()) or admin.resolve() != admin or Path(git("rev-parse", "--show-toplevel")).resolve() != root:
        fail("select the main checkout of an existing repository")
    if parent and not Path(git("rev-parse", "--absolute-git-dir")).resolve().is_relative_to(parent):
        fail(f"external submodule Git directory: {root}")
    for key in git("config", "--name-only", "--list", "-z").split("\0"):
        if key.startswith("filter.") and key.endswith((".process", ".clean", ".smudge", ".required")):
            options.extend(["-c", key + ("=false" if key.endswith(".required") else "=")])
    return git


def worktree_changes(root, git, blocked, prefix=""):
    index = git("ls-files", "-v", "--stage", "-z").split("\0")[:-1]
    if any(not entry.startswith("H ") for entry in index):
        blocked.append(f"resolve sparse, hidden or unmerged index entries in {prefix or '.'}")
    changes = git("status", "--porcelain", "--no-renames", "--untracked-files=all", "--ignored=matching", "--ignore-submodules=dirty", "-z")
    for entry in changes.split("\0")[:-1]:
        if not prefix or not entry.startswith("!!"):
            yield entry[:3] + prefix + entry[3:]
    for entry in index:
        if not entry.startswith("H 160000 "):
            continue
        name = entry.split("\t", 1)[1]
        path = root / prefix / name
        print(f"review submodule {prefix}{name}")
        if not os.path.lexists(path):
            continue
        if path.resolve() != path or not path.is_dir() or (not (path / ".git").exists() and any(path.iterdir())):
            blocked.append(f"dirty worktree: {prefix}{name}")
        elif (path / ".git").exists():
            yield from worktree_changes(root, repository(path, root), blocked, prefix + name + "/")


def inventory(root, git, keep):
    admin = root / ".git"
    revision = git("rev-parse", "--verify", "HEAD^{commit}")
    branch = git("branch", "--show-current")
    trees = git("worktree", "list", "--porcelain")
    refs = dict(line.split(" ", 1) for line in git("for-each-ref", "--format=%(refname) %(objectname)").splitlines())
    tag = refs.pop(TAG, None)
    print(f"target {root} {branch} {revision}\n{trees}")
    blocked = []
    if not branch or branch.startswith(("plan/", "milestone/")) or sum(line.startswith("worktree ") for line in trees.splitlines()) != 1:
        blocked.append("resolve linked worktrees and select the main branch")
    if any((admin / name).exists() for name in ("MERGE_HEAD", "rebase-merge", "rebase-apply", "CHERRY_PICK_HEAD", "REVERT_HEAD", "sequencer", "index.lock")):
        blocked.append("finish the current Git operation")
    if tag and (tag != revision or git("for-each-ref", "--format=%(symref)", TAG)):
        blocked.append(f"conflicting {TAG} at {tag}")
    pending = set(git("branch", "--all", "--no-merged", "HEAD", "--format=%(refname:short)").splitlines())
    for name in sorted(pending):
        print(f"unmerged {name}")
    if pending != set(keep):
        blocked.append("resolve unmerged branches or specify each --keep-branch NAME")
    tracked = set(git("ls-tree", "-r", "--name-only", "-z", "HEAD").split("\0")[:-1])
    if {LOCK, MANIFEST} <= tracked or {"AGENTS.md", "tools/setup.py", "tools/provider.py", PROVIDERS} <= tracked:
        fail("installed setup detected, use setup-update or the legacy release guide")
    if BINDINGS in tracked or os.path.lexists(root / BINDINGS):
        blocked.append(f"collision: {BINDINGS}. Preserve it under another name and commit tracked changes before takeover")
    paths = git("config", "--get-all", "core.hooksPath").splitlines()[:-1]
    if paths:
        print("review configured hooks path")
    hooks = {"config": (admin / "config").stat().st_mtime_ns}
    if (admin / "hooks").resolve() != admin / "hooks" or (admin / "refs/tags").resolve() != admin / "refs/tags":
        fail("linked Git hooks or tags directory")
    for path in sorted((admin / "hooks").glob("*")):
        if not path.name.endswith(".sample"):
            print(f"review hook {path.name}")
            hooks[path.name] = path.lstat().st_mtime_ns
    changes = list(worktree_changes(root, git, blocked))
    for name in sorted(tracked):
        if name.startswith((".", "tools/", "docs/", "experiments/")) or any(word in name.lower() for word in ("test", "wiki", "proto", "eval")):
            print(f"review {name}")
    ignored = {}
    for entry in changes:
        print(f"{entry[:2]} {entry[3:]}")
        if entry.startswith("!!"):
            ignored[entry[3:]] = (root / entry[3:]).lstat().st_mtime_ns
        elif entry[0] not in " ?":
            blocked.append(f"staged change: {entry[3:]}")
    return revision, tag, tracked, changes, blocked, [str(root), revision, branch, refs, trees, hooks, paths, ignored]


def takeover(args):
    root = args.target.resolve(strict=True)
    if ROOT.is_relative_to(root) or args.zip.resolve().is_relative_to(root):
        fail("use a separate trusted checkout and release outside the target")
    files, source = load_zip(args.zip, with_checksum=True)
    info, rules = lock(files[LOCK]), manifest(files[MANIFEST])
    if info["version"] == "0.0.0" or not {PROVIDERS, "tools/project.py", "AGENTS.md"} <= files.keys():
        fail("expected a complete project release")
    print(f"release {info['version']} {info['revision']} SHA256 {source}")
    git = repository(root)
    revision, tag, tracked, changes, blocked, context = inventory(root, git, args.keep_branch)
    if any(owner(rules, name) in ("", "template") for name in files):
        fail("unexpected file in the release")
    remove, overwrite = set(args.remove), set(args.replace)
    if any(name.startswith("docs/wiki/") for name in tracked):
        print('keep existing docs/wiki/ and omit all wiki seeds. Bind wiki = "off", then switch it off with python -m tools.wiki_write off after the initialization (D2453)')
        files = {name: data for name, data in files.items() if not name.startswith("docs/wiki/") and name != "docs/WIKI_PLAN.md"}
    custom = {name for name in tracked - files.keys() - remove if name.startswith(".agents/") and owner(rules, name) != "generated"}
    if custom and not blocked:
        files = {name: data for name, data in files.items() if owner(rules, name) != "generated"}
        edits = {name: (None, data) for name, data in files.items()}
        files.update(generated(root, custom, rules, edits))
    if remove - tracked or remove & files.keys():
        fail("--remove needs a tracked file outside the release")
    if overwrite - (tracked & files.keys()):
        fail("--replace needs a tracked release collision")
    resume = tag == revision and args.command == "apply"
    pending = {}
    additions = b"".join(name.encode() + b"\0" for name in files.keys() - tracked)
    for name in git("check-ignore", "-z", "--stdin", data=additions).split("\0")[:-1]:
        blocked.append(f"ignored release path: {name}")
    for name in sorted(files.keys() | remove):
        validate_path(name)
        path = root / name
        before = None
        after = files.get(name)
        if name in tracked:
            if name not in overwrite and name not in remove and owner(rules, name) == "project" and name != ".agents/mcp.yaml":
                print(f"keep {name}")
                continue
            before = git("cat-file", "blob", f"HEAD:{name}", raw=True)
            if name in (".gitattributes", ".gitignore") and name not in overwrite:
                after = after if before == after else after + before
            elif before != after and name not in overwrite and name not in remove:
                blocked.append(f"collision: {name}")
                continue
        if not resume and name not in tracked and os.path.lexists(path):
            blocked.append(f"untracked or ignored file: {name}")
            continue
        current = local(root, name, {name} if path.exists() else set())
        if any((root / parent).exists() and not (root / parent).is_dir() for parent in Path(name).parents):
            blocked.append(f"parent path collision: {name}")
        if before == after:
            continue
        if current != before and not (resume and current == after) and not (current and before and current.replace(b"\r\n", b"\n") == before):
            blocked.append(f"changed, untracked or ignored file: {name}")
        if os.path.lexists(path.with_name(path.name + ".tmp")):
            blocked.append(f"temporary file collision: {name}.tmp")
        pending[name] = current, after
        action = "remove" if after is None else "add" if before is None else "replace" if name in overwrite else "merge"
        print(f"{action} {name}")
    for entry in changes:
        name = entry[3:]
        if entry.startswith("!!"):
            if name.startswith(".agents/"):
                blocked.append(f"ignored provider source: {name}")
        elif not resume or name not in pending or pending[name][0] != pending[name][1]:
            blocked.append(f"dirty worktree: {name}")
    if blocked:
        fail("\n".join(blocked))
    outputs = {name: hashlib.sha256(after).hexdigest() for name, (_, after) in pending.items() if after is not None}
    plan = [context, source, sorted(remove), sorted(overwrite), outputs]
    approval = hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()
    if args.command == "preview":
        print(f"approval {approval}")
        return
    if args.approve != approval:
        fail("approval does not match the preview")
    operation = "verify" if tag else "create"
    git("update-ref", "--stdin", data=f"verify HEAD {revision}\n{operation} {TAG} {revision}\n".encode())
    for name, (current, after) in pending.items():
        if current == after:
            continue
        if local(root, name, {name} if current is not None else set()) != current:
            fail(f"{name} changed during takeover")
        replace(root, name, after)
    print("Release files ready for review. Complete project-init with only the approved paths.")


def run(argv):
    if argv == ["selftest"]:
        from tools.project_takeover_test import selftest

        return selftest()
    parser = argparse.ArgumentParser(prog="python -m tools.project_takeover", epilog="Run selftest with disposable repositories.")
    parser.add_argument("command", choices=["preview", "apply"])
    parser.add_argument("--target", type=Path, required=True)
    parser.add_argument("--zip", type=Path, required=True)
    for option in ("--replace", "--remove", "--keep-branch"):
        parser.add_argument(option, action="append", default=[])
    parser.add_argument("--approve")
    args = parser.parse_args(argv)
    if bool(args.approve) != (args.command == "apply"):
        parser.error("only apply requires --approve DIGEST")
    try:
        takeover(args)
    except (OSError, ValueError, RecursionError) as error:
        fail(f"project takeover failed: {error}")


if __name__ == "__main__":
    main(run)
