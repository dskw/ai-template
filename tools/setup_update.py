import argparse
import http.client
import json
import os
import subprocess
import sys
import tempfile
import tomllib
import urllib.request
from pathlib import Path

from tools import migrate
from tools._lib import ROOT, TOOL_COMMIT, Fail, dirty_files, fail, main, read, read_meta, run as shell, write_bytes
from tools.setup_archive import LOCK, MANIFEST, MAX_ZIP, REPOSITORY, load_zip, lock, manifest, owner, validate_path, version

PROVIDERS = ".agents/.generated/manifest.json"
BINDINGS = "tools/project.toml"


def download(url, limit):
    try:
        with urllib.request.urlopen(url, timeout=30) as response:
            data = response.read(limit + 1)
    except (OSError, http.client.HTTPException) as error:
        fail(f"{url}: download failed: {error}")
    if len(data) > limit:
        fail(f"{url}: response too large")
    return data


def latest():
    try:
        info = json.loads(download(f"https://api.github.com/repos/{REPOSITORY}/releases/latest", 1024 * 1024))
    except (ValueError, RecursionError):
        fail("invalid GitHub release response")
    if not isinstance(info, dict) or info.get("draft") is not False or info.get("prerelease") is not False:
        fail("expected a stable GitHub release")
    tag = info.get("tag_name")
    if not isinstance(tag, str) or not tag.startswith("v"):
        fail("expected a setup tag vX.Y.Z")
    version(tag[1:])
    return tag[1:]


def release(number):
    version(number)
    url = f"https://github.com/{REPOSITORY}/releases/download/v{number}/ai-template-{number}"
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / f"ai-template-{number}.zip"
        for suffix, limit in [(".sha256", 1024), (".zip", MAX_ZIP)]:
            write_bytes(path.with_suffix(suffix), download(url + suffix, limit))
        files = load_zip(path)
    if lock(files[LOCK])["version"] != number:
        fail(f"{LOCK}: wrong version for v{number}")
    return files


def git(root, *args, paths=None):
    data = None
    env = os.environ.copy()
    if paths:
        for key in ("GIT_LITERAL_PATHSPECS", "GIT_GLOB_PATHSPECS", "GIT_NOGLOB_PATHSPECS", "GIT_ICASE_PATHSPECS"):
            env.pop(key, None)
        args = (*args, "--pathspec-from-file=-", "--pathspec-file-nul")
        data = b"".join(b":(literal)" + name.encode() + b"\0" for name in paths)
    if args[0] == "commit":
        env[TOOL_COMMIT] = "1"
    result = subprocess.run(["git", *args], cwd=root, input=data, capture_output=True, env=env)
    if result.returncode:
        fail(f"git {args[0]} failed: {(result.stderr + result.stdout).decode('utf-8', 'replace').strip()}")
    return result.stdout.decode("utf-8").rstrip("\n")


def preflight(root, allow_milestone, clean=True):
    admin = root / ".git"
    if not admin.is_dir() or Path(git(root, "rev-parse", "--show-toplevel")).resolve() != root:
        fail("run the update in the main repository")
    if any((admin / name).exists() for name in ("MERGE_HEAD", "rebase-merge", "rebase-apply", "CHERRY_PICK_HEAD", "REVERT_HEAD", "sequencer")):
        fail("finish the Git operation first")
    if clean and dirty_files(root):
        fail("commit or stash all changes before an update")
    expected = tomllib.loads(read(root / BINDINGS)).get("main_branch") if (root / BINDINGS).exists() else "main"
    opened = [p for p in (root / "docs/milestones").glob("M*.md") if read_meta(read(p), p).get("status") == "open"]
    if opened:
        if len(opened) != 1 or not allow_milestone:
            fail("close the open milestone or use --allow-milestone on its branch")
        expected = f"milestone/{opened[0].stem}"
    else:
        # the branch of a parked milestone waits for its reopening and blocks no update
        names = git(root, "branch", "--list", "milestone/*", "--format=%(refname:short)").splitlines()
        if any(not git(root, "log", "-1", "--format=%s", name, "--").startswith("Milestone parked: ") for name in names):
            fail("check out the open milestone branch before an update")
        for path in (root / "docs/plans").glob("M*/plan.md"):
            if read_meta(read(path), path).get("status") not in ("closed", "draft"):
                fail(f"close the active plan {path.parent.name} first")
    current = git(root, "branch", "--show-current")
    if not current or current.startswith("plan/") or current != expected:
        fail(f"check out {expected} before an update")
    for linked in git(root, "worktree", "list", "--porcelain").split("\n\n")[1:]:
        path, *fields = linked.split("\n")
        if f"branch refs/heads/{current}" in fields:
            fail(f"branch {current} is also checked out in {path.removeprefix('worktree ')}")
    return git(root, "rev-parse", "HEAD")


def local(root, name, tracked):
    validate_path(name)
    path = root / name
    if path.resolve() != path or path.is_symlink() or path.exists() != (name in tracked) or (path.exists() and not path.is_file()):
        fail(f"{name}: unsafe path or untracked file")
    return path.read_bytes() if path.exists() else None


def merge(base, here, new):
    if here == base:
        return new
    if None in (base, here, new) or any(b"\0" in data for data in (base, here, new)):
        fail("conflict")
    with tempfile.TemporaryDirectory() as folder:
        for name, data in [("local", here), ("base", base), ("new", new)]:
            write_bytes(Path(folder) / name, data)
        result = subprocess.run(["git", "merge-file", "-p", "local", "base", "new"], cwd=folder, capture_output=True)
    if result.returncode:
        fail("conflict")
    return result.stdout


def changes(root, tracked, base, new, legacy, origin, gone):
    """The merged setup files. `origin` names the base path of each file that a migration moves, `gone` each path that
    a migration takes away."""
    old_rules, new_rules = manifest(base[MANIFEST]), manifest(new[MANIFEST])
    here = local(root, MANIFEST, tracked)
    if not legacy and here != base[MANIFEST]:
        fail(f"{MANIFEST}: installed manifest differs from the base release")
    result, conflicts = {}, []
    for name in sorted((base.keys() | new.keys()) - {LOCK}):
        group = owner(new_rules, name) or (owner(old_rules, name) if name not in new else "")
        if group not in ("setup", "mixed") or owner(old_rules, name) not in ("setup", "mixed", "") or name in gone:
            continue
        before = None if legacy and name == MANIFEST else base.get(origin.get(name, name))
        after = new.get(name)
        if before == after:
            continue
        current = local(root, name, tracked)
        if current is None and name in origin:
            current = local(root, origin[name], tracked)
        if current == after:
            continue
        try:
            merged = merge(before, current, after)
        except Fail:
            conflicts.append(name)
            continue
        if merged != current:
            result[name] = (current, merged)
    if conflicts:
        fail("setup conflicts, no changes written:\n" + "\n".join(conflicts))
    return result


def verify(root, name, *args):
    code, output = shell([sys.executable, "-B", "-m", "tools." + name, *args], cwd=root)
    if code:
        fail(f"tools.{name} failed:\n{output.strip()}")
    return output.strip()


def provider_paths(path, rules):
    data = json.loads(path.read_bytes())
    if not isinstance(data, dict) or not isinstance(data.get("files"), list):
        fail(f"invalid {PROVIDERS}")
    for name in data["files"]:
        validate_path(name)
        if owner(rules, name) != "generated":
            fail(f"unexpected provider output {name}")
    return {*data["files"], PROVIDERS}


def generated(root, tracked, rules, edits):
    with tempfile.TemporaryDirectory() as folder:
        stage = Path(folder)
        for name in tracked | edits.keys():
            if not (name == "AGENTS.md" or name.startswith(("tools/", ".agents/"))) or owner(rules, name) == "generated":
                continue
            data = edits[name][1] if name in edits else local(root, name, tracked)
            if data is not None:
                write_bytes(stage / name, data)
        verify(stage, "provider")
        return {name: (stage / name).read_bytes() for name in provider_paths(stage / PROVIDERS, rules)}


def replace(root, name, data):
    path = root / name
    if data is None:
        path.unlink()
        migrate.prune(root, path.parent)
    else:
        temp = path.with_name(path.name + ".tmp")
        if temp.exists() or temp.is_symlink():
            fail(f"temporary file already exists for {name}")
        try:
            write_bytes(path, data)
        finally:
            temp.unlink(missing_ok=True)


def migrated(root, number, script, rules):
    """Runs one migration script and commits its changes under the version."""
    migrate.apply(root, number, script)
    names = dirty_files(root)
    outside = [name for name in names if any(owner(item, name) not in migrate.OWNERS for item in rules)]
    if outside:
        fail(f"migration {number} changed files outside the project:\n" + "\n".join(outside))
    if names:
        git(root, "add", "-A", paths=names)
        # the installed hooks belong to the base release and cannot judge a migrated tree; the target check judges it
        git(root, "commit", "--no-verify", "--only", "-m", f"Setup migration: {number}", paths=names)
        print(f"migration {number}: {len(names)} files")


def rollback(root, revision, error, scripts):
    """Returns the checkout to `revision` after a failed update. `scripts` tells that a migration script failed:
    then each change of the work tree comes from the script and leaves. Else only the migration commits leave."""
    try:
        if scripts:
            git(root, "reset", "--hard", revision)
            for name in dirty_files(root):
                replace(root, name, None)
        elif git(root, "rev-parse", "HEAD") != revision:
            git(root, "reset", "--keep", revision)
    except Fail as failure:
        fail(f"{error}\nthe return to the starting commit {revision} failed: {failure}")


def notice(number):
    return f"pending migration {number}: follow {migrate.FOLDER}{number}.md, then run python -m tools.setup_update resolve"


def resolve(root, current, installed, allow_milestone):
    """Runs the verification of each instruction step of the pending version and commits the work with the lock."""
    number = current["pending"]
    revision = preflight(root, allow_milestone, clean=False)
    if subprocess.run(["git", "show", f"HEAD:{LOCK}"], cwd=root, capture_output=True).stdout != installed:
        fail(f"{LOCK} differs from its commit: an update stopped early, restore the checkout first")
    files = migrate.installed(root)
    text = files.get(f"{migrate.FOLDER}{number}.md")
    if text is None:
        fail(f"missing {migrate.FOLDER}{number}.md")
    for step, _, _, command in migrate.steps(number, text):
        code, output = shell([sys.executable, "-B", *command], cwd=root)
        if code:
            fail(f"migration {number} step {step}: {' '.join(command)} failed:\n{output.strip()}")
    later = [item for item, _, text in migrate.chain(files, number, current["version"]) if text]
    replace(root, LOCK, migrate.with_pending(installed, later[0] if later else None))
    names = []
    try:
        if not later:
            verify(root, "check")
        names = dirty_files(root)
        print("commit " + ", ".join(names))
        git(root, "add", "-A", paths=names)
        git(root, "commit", "--only", "-m", f"Setup migration resolved: {number}", paths=names)
    except BaseException:
        if git(root, "rev-parse", "HEAD") == revision:
            if names:
                git(root, "restore", "--staged", paths=names)
            replace(root, LOCK, installed)
        raise
    print(notice(later[0]) if later else f"resolved migration {number}, setup {current['version']} is complete")


def apply(root, revision, edits, tracked, new, installed, pending):
    if git(root, "rev-parse", "HEAD") != revision or dirty_files(root) or local(root, LOCK, tracked) != installed:
        fail("project changed during the update")
    written = {}
    staged = False
    try:
        for name, (before, after) in edits.items():
            if local(root, name, tracked) != before:
                fail(f"{name} changed during the update")
            written[name] = before
            replace(root, name, after)
        if (root / BINDINGS).exists():
            verify(root, "project", "check")
        verify(root, "provider", "check")
        if not pending:
            verify(root, "check")
        if git(root, "rev-parse", "HEAD") != revision or set(dirty_files(root)) - edits.keys():
            fail("project changed during the checks")
        replace(root, LOCK, migrate.with_pending(new[LOCK], pending) if pending else new[LOCK])
        written[LOCK] = installed
        sizes = verify(root, "check", "sizes", "--since", revision)
        git(root, "add", "-A", paths=written)
        staged = True
        number = lock(new[LOCK])["version"]
        git(root, "commit", "--only", "-m", f"Setup updated: {number}", "-m", sizes, paths=written)
    except BaseException:
        if git(root, "rev-parse", "HEAD") == revision:
            try:
                if staged:
                    git(root, "restore", "--staged", paths=written)
            finally:
                for name, data in reversed(written.items()):
                    path = root / name
                    if (path.read_bytes() if path.exists() else None) != data:
                        replace(root, name, data)
        raise
    print(f"updated setup to {number}, {len(written)} files")
    if pending:
        print(notice(pending))
    if ".codex/hooks.json" in written:
        print("Codex: review and trust the changed hooks in /hooks")


def update(args):
    root = args.target.resolve()
    installed = (root / LOCK).read_bytes() if (root / LOCK).is_file() else None
    current = lock(installed) if installed is not None else None
    if current and current.get("pending"):
        if args.command != "resolve":
            fail(notice(current["pending"]))
        return resolve(root, current, installed, args.allow_milestone)
    if args.command == "resolve":
        fail("no migration is pending")
    new = load_zip(args.zip) if args.zip else None
    number = lock(new[LOCK])["version"] if new else latest()
    if current and current["version"] == number:
        if new and current != lock(new[LOCK]):
            fail(f"{LOCK}: different revisions of {number}")
        print(f"setup {number} is current")
        return
    if current and version(current["version"]) > version(number):
        fail(f"refusing a downgrade to {number}")
    print(f"setup {current['version'] if current else 'unlocked'} -> {number}")
    if args.command == "check":
        return
    revision = preflight(root, args.allow_milestone)
    if not current and not args.base:
        fail("unlocked project: supply the legacy base ZIP with --base")
    base = load_zip(args.base) if args.base else release(current["version"])
    if current and current != lock(base[LOCK]):
        fail(f"{LOCK}: base release does not match the installed lock")
    if not current and lock(base[LOCK])["version"] != "0.0.0":
        fail("unlocked project: expected a legacy base ZIP with version 0.0.0")
    new = new or release(number)
    tracked = set(git(root, "ls-files", "-z").split("\0"))
    if local(root, LOCK, tracked) != installed:
        fail(f"{LOCK} changed during the update")
    old_rules, rules = manifest(base[MANIFEST]), manifest(new[MANIFEST])
    found = migrate.chain(new, lock(base[LOCK])["version"], number)
    origin, gone, dropped = migrate.paths(found, old_rules, rules)
    # a removal takes a file with local content: a mixed file stops like a merge conflict, a project file shows in the preview
    edited = {name for name in dropped.values() if base.get(name) is not None and local(root, name, tracked) not in (None, base[name])}
    conflicts = sorted(name for name in edited if owner(old_rules, name) == "mixed")
    if conflicts:
        fail("setup conflicts, no changes written:\n" + "\n".join(conflicts))
    edits = changes(root, tracked, base, new, current is None, origin, gone)
    old_outputs = generated(root, tracked, old_rules, {})
    modified = [name for name, data in old_outputs.items() if local(root, name, tracked) != data]
    if modified:
        fail("provider files differ from the installed sources, no changes written:\n" + "\n".join(sorted(modified)))
    preview = args.command == "diff"
    if preview:
        for line in migrate.preview(root, found, args.trust_preview, edited):
            print(line)
        return finish(root, revision, args, base, new, installed, tracked, edits, old_outputs, found)
    scripts = True
    try:
        for item, script, _ in found:
            if script:
                migrated(root, item, script, (old_rules, rules))
        scripts = False
        if git(root, "rev-parse", "HEAD") != revision:
            tracked = set(git(root, "ls-files", "-z").split("\0"))
            edits = changes(root, tracked, base, new, current is None, origin, gone)
        finish(root, git(root, "rev-parse", "HEAD"), args, base, new, installed, tracked, edits, old_outputs, found)
    except BaseException as error:
        rollback(root, revision, error, scripts)
        raise


def finish(root, revision, args, base, new, installed, tracked, edits, old_outputs, found):
    """Adds the provider changes to `edits`, then prints the preview or writes and commits the update."""
    preview = args.command == "diff"
    estimate = preview and not args.trust_preview
    old_rules, rules = manifest(base[MANIFEST]), manifest(new[MANIFEST])
    if estimate:
        previous = {name: data for name, data in base.items() if owner(old_rules, name) == "generated"}
        outputs = {name: data for name, data in new.items() if owner(rules, name) == "generated"}
    else:
        previous = old_outputs
        outputs = generated(root, tracked, rules, edits)
    for name in sorted(previous.keys() | outputs.keys()):
        if not estimate and name not in previous and local(root, name, tracked) is not None:
            fail(f"{name}: provider output would overwrite a local file")
        if previous.get(name) != outputs.get(name):
            edits[name] = previous.get(name), outputs.get(name)
    if preview:
        for name, (before, after) in edits.items():
            provider = name in previous or name in outputs
            status = "add" if before is None else "delete" if after is None else "merge" if not provider and before != base.get(name) else "update"
            suffix = " (provider estimate)" if provider and estimate else ""
            print(f"{status} {name}{suffix}")
        print(f"{len(edits)} setup files, update {LOCK}")
        if estimate:
            print("For exact provider and migration changes, use --zip PATH --trust-preview with a trusted ZIP.")
        return
    apply(root, revision, edits, tracked, new, installed, next((item for item, _, text in found if text), None))


def run(argv):
    if argv == ["selftest"]:
        from tools.setup_update_test import selftest

        return selftest()
    parser = argparse.ArgumentParser(prog="python -m tools.setup_update", epilog="Run selftest to check the updater.")
    parser.add_argument("command", choices=["check", "diff", "apply", "resolve"])
    parser.add_argument("--target", type=Path, default=ROOT)
    parser.add_argument("--zip", type=Path, help="trusted local release ZIP with adjacent .sha256")
    parser.add_argument("--base", type=Path, help="trusted installed release ZIP with adjacent .sha256")
    parser.add_argument("--allow-milestone", action="store_true")
    parser.add_argument("--trust-preview", action="store_true", help="run the provider generator from the trusted local ZIP during diff")
    args = parser.parse_args(argv)
    if args.trust_preview and (args.command != "diff" or not args.zip):
        parser.error("--trust-preview needs diff --zip PATH")
    try:
        update(args)
    except (OSError, ValueError, RecursionError) as error:
        fail(f"setup update failed: {error}")


if __name__ == "__main__":
    main(run)
