import hashlib
import io
import json
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from tools._lib import ROOT, dirty_files, fail, read, write, write_bytes
from tools import fixture, migrate
from tools.migrate_test import ROW, SCRIPT, TABLE
from tools.setup_archive import LOCK, MANIFEST, REPOSITORY, lock
from tools.setup_update import git


def package(path, number, files, schema=1, rules=None):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(LOCK, f'schema = {schema}\nrepository = "{REPOSITORY}"\nversion = "{number}"\nrevision = "{"a" * 40}"\n')
        archive.writestr(MANIFEST, rules or (ROOT / MANIFEST).read_bytes())
        for name, data in files.items():
            archive.writestr(name, data)
    data = buffer.getvalue()
    write_bytes(path, data)
    write(path.with_suffix(".sha256"), f"{hashlib.sha256(data).hexdigest()}  {path.name}\n")


def selftest():
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder) / "game"
        root.mkdir()
        old, new = root.parent / "old.zip", root.parent / "new.zip"

        def command(*args, expected="", cwd=root):
            result = fixture.process(args, cwd=cwd)
            output = result.stdout + result.stderr
            if expected not in output or (result.returncode != 0) != bool(expected):
                fail(f"setup_update selftest: {args}, expected {expected or 'success'}, got {output}")
            return output

        def update(action, expected="", *args):
            return command(sys.executable, "-B", "-m", "tools.setup_update", action, "--target", root, "--base", old, "--zip", new,
                           *args, expected=expected, cwd=ROOT)

        skill = ".agents/skills/sample/SKILL.md"
        source = "---\nname: sample\ndescription: Show a sample\n---\n"
        package(old, "0.0.0", {"AGENTS.md": "base\nline\nend\n", "tools/removed.py": "", "README.md": "old\n", skill: source})
        package(new, "1.0.0", {"../escape": ""})
        update("check", "unsafe setup path")
        write(new.with_suffix(".sha256"), "wrong\n")
        update("check", "SHA256 mismatch")
        fixture.share()
        fixture.copy(root, (".agents/source/agents/*.md", ".agents/hooks.yaml", ".gitignore", ".gitattributes"))
        write(root / skill, source)
        write(root / ".agents/skills/local/SKILL.md", source.replace("sample", "local"))
        write(root / ".codex/local.toml", "custom = true\n")
        write(root / ".agents/mcp.yaml", "[]\n")
        write(root / "tools/project.toml", 'main_branch = "main"\n')
        write(root / "AGENTS.md", "local\nline\nend\n")
        write(root / "tools/removed.py", "")
        write(root / "README.md", "local\n")
        command(sys.executable, "-B", "-m", "tools.provider")
        command("git", "init", "-b", "main")
        for key, value in (("user.name", "Setup"), ("user.email", "setup@example.invalid"), ("commit.gpgSign", "false")):
            command("git", "config", "--local", key, value)
        command("git", "add", ".")
        command("git", "commit", "-m", "Install")
        package(new, "1.0.0", {"AGENTS.md": "conflict\nline\nend\n", "tools/added.py": ""})
        update("apply", "setup conflicts")
        if dirty_files(root):
            fail("setup_update selftest: conflict changed the tree")
        package(new, "1.0.0", {"AGENTS.md": "base\nline\nchanged\n", "tools/added.py": "", "README.md": "new\n", ".codex/hooks.json": "{}\n"})
        write(root / "untracked", "")
        update("apply", "commit or stash")
        (root / "untracked").unlink()
        shared = root.parent / "other checkout"
        command("git", "worktree", "add", "--force", shared, "main")
        for action in ("diff", "apply"):
            message = update(action, shared.name)
            if "main" not in message:
                fail("setup_update selftest: missing shared branch name")
        command("git", "switch", "--detach", cwd=shared)
        update("diff")
        command("git", "switch", "-c", "plan/M001-P001")
        update("apply", "check out main", "--allow-milestone")
        command("git", "switch", "main")
        write(root / "docs/plans/M001-P001-sample/plan.md", "---\nstatus: in progress\n---\n")
        command("git", "add", "docs")
        command("git", "commit", "-m", "Plan")
        update("apply", "close the active plan M001-P001-sample")
        command("git", "switch", "-c", "milestone/M001-sample")
        write(root / "docs/milestones/M001-sample.md", "---\nstatus: open\n---\n")
        command("git", "add", "docs")
        command("git", "commit", "-m", "Milestone")
        command("git", "switch", "main")
        update("apply", "check out the open milestone branch", "--allow-milestone")
        command("git", "switch", "milestone/M001-sample")
        before = command("git", "rev-parse", "HEAD")
        update("diff", "close the open milestone")
        diff = update("diff", "", "--allow-milestone")
        if "README.md" in diff or not all(item in diff for item in ["merge AGENTS.md", "add tools/added.py", "delete tools/removed.py"]):
            fail(f"setup_update selftest: unexpected diff {diff}")
        if "add .codex/hooks.json (provider estimate)" not in diff:
            fail("setup_update selftest: missing provider estimate")
        output = ".claude/skills/sample/SKILL.md"
        exact = update("diff", "", "--allow-milestone", "--trust-preview")
        if f"delete {output}" not in exact or ".codex/hooks.json" in exact or ".codex/local.toml" in exact:
            fail(f"setup_update selftest: incorrect provider preview {exact}")
        approved = new.read_bytes()
        write_bytes(new, approved + b"changed")
        update("apply", "SHA256 mismatch", "--allow-milestone")
        write_bytes(new, approved)
        update("apply", "tools/project.toml: the key 'product_terms' is missing", "--allow-milestone")
        if dirty_files(root) or command("git", "rev-parse", "HEAD") != before or (root / LOCK).exists():
            fail("setup_update selftest: failed validation changed the tree or lock")
        write(root / output, "Local provider edit\n")
        command("git", "commit", "-am", "Local provider edit")
        before = command("git", "rev-parse", "HEAD")
        for action in ("diff", "apply"):
            message = update(action, "provider files differ", "--allow-milestone")
            if output not in message or dirty_files(root) or command("git", "rev-parse", "HEAD") != before:
                fail(f"setup_update selftest: {action} lost a provider edit or failed to report it")
        details = root / ".agents/.generated/manifest.json"
        data = json.loads(details.read_bytes())
        data["files"].append(".codex/local.toml")
        write(details, json.dumps(data, indent=2) + "\n")
        command("git", "commit", "-am", "Extra manifest entry")
        message = update("apply", "provider files differ", "--allow-milestone")
        if details.name not in message or dirty_files(root):
            fail("setup_update selftest: missed extra provider manifest entry")
        command("git", "config", "--local", "core.hooksPath", ".git/hooks")
        write(root / ".git/info/exclude", "/target/\n")
        hook = root / ".git/hooks/pre-commit"
        write(hook, "#!/bin/sh\ngit check-ignore -q --no-index -- target/debug/assets || exit 1\necho checked > .git/checked\n")
        hook.chmod(0o755)
        literal, other = "tools/value [ab].txt", "tools/value a.txt"
        for name in (literal, other):
            write(root / name, "setup\n")
        git(root, "add", "-A", paths=[literal])
        if command("git", "diff", "--cached", "--name-only").strip() != literal:
            fail("setup_update selftest: add expanded a literal path")
        command("git", "add", "--", other)
        git(root, "commit", "--only", "-m", "Setup update", paths=[literal])
        if not (root / ".git/checked").is_file() or command("git", "diff", "--cached", "--name-only").strip() != other:
            fail("setup_update selftest: the commit skipped the hook or included an unrelated path")
    migrations()
    print("setup_update selftest passed")


def migrations():
    """An update over two migrations: a move of an edited mixed file, a pending instruction file and a failed script."""
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder) / "game"
        root.mkdir()
        old, new = root.parent / "old.zip", root.parent / "new.zip"

        def command(*args, expected="", cwd=root):
            result = fixture.process(args, cwd=cwd)
            output = result.stdout + result.stderr
            if expected not in output or (result.returncode != 0) != bool(expected):
                fail(f"setup_update selftest: {args}, expected {expected or 'success'}, got {output}")
            return output

        def update(action, expected="", *args):
            inputs = () if action == "resolve" else ("--base", old, "--zip", new)
            return command(sys.executable, "-B", "-m", "tools.setup_update", action, "--target", root, *inputs, *args, expected=expected, cwd=ROOT)

        rules, moved = "docs/OLD_RULES.md", "docs/NEW_RULES.md"
        owners = (ROOT / MANIFEST).read_bytes().replace(b"mixed = [", f'mixed = [\n    "{rules}", "{moved}",'.encode())
        script = SCRIPT.replace("MOVED = {", f'MOVED = {{"{rules}": "{moved}", ')
        package(old, "4.4.0", {rules: "one\ntwo\nthree\n", "AGENTS.md": "base\n"}, 1, owners)
        files = {moved: "one\ntwo\nthree\nfour\n", "AGENTS.md": "base\n", migrate.FOLDER + "4.5.0.md": TABLE + ROW, migrate.FOLDER + "4.6.0.py": script}
        package(new, "4.6.0", files, 2, owners)
        fixture.share()
        fixture.copy(root, (".agents/source/agents/*.md", ".agents/hooks.yaml", ".gitignore", ".gitattributes"))
        for name, text in ((rules, "zero\none\ntwo\nthree\n"), ("AGENTS.md", "base\n"), ("docs/IDEAS.md", "idea\n"), ("CHANGELOG.md", "old\n"),
                           ("docs/notes.md", "See docs/IDEAS.md.\n"), (".agents/mcp.yaml", "[]\n"),
                           (".agents/skills/sample/SKILL.md", "---\nname: sample\ndescription: Show a sample\n---\n")):
            write(root / name, text)
        write_bytes(root / LOCK, zipfile.ZipFile(old).read(LOCK))
        write_bytes(root / MANIFEST, owners)
        # the full check needs a whole project, so the fixture records each call and the release check runs the real one
        write(root / "tools/check.py", "import sys\nfrom pathlib import Path\n\nwith Path('.git/checks').open('a') as log:\n    log.write(' '.join(sys.argv[1:]) + '\\n')\n"
              "if Path('.git/fail').exists():\n    Path('foreign.txt').write_text('work')\n    sys.exit(1)\n")
        command(sys.executable, "-B", "-m", "tools.provider")
        command("git", "init", "-b", "main")
        for key, value in (("user.name", "Setup"), ("user.email", "setup@example.invalid"), ("commit.gpgSign", "false")):
            command("git", "config", "--local", key, value)
        command("git", "add", ".")
        command("git", "commit", "-m", "Install")
        start = command("git", "rev-parse", "HEAD")
        diff = update("diff")
        expected = [f"migration 4.6.0: move {rules} -> {moved}", "migration 4.6.0: remove CHANGELOG.md", "instructions 4.5.0 step 1:", f"merge {moved}"]
        if not all(item in diff for item in expected) or f"delete {rules}" in diff or "rewrite" in diff:
            fail(f"setup_update selftest: unexpected migration preview {diff}")
        if "migration 4.6.0: rewrite docs/notes.md" not in update("diff", "", "--trust-preview"):
            fail("setup_update selftest: a trusted preview shows the script changes")
        removal = SCRIPT.replace('REMOVED = ["CHANGELOG.md"]', f'REMOVED = ["CHANGELOG.md", "{rules}"]')
        package(new, "4.6.0", {"AGENTS.md": "base\n", migrate.FOLDER + "4.6.0.py": removal}, 2, owners)
        for action in ("diff", "apply"):
            if rules not in update(action, "setup conflicts") or dirty_files(root):
                fail("setup_update selftest: a migration removed an edited mixed file")
        broken = files | {migrate.FOLDER + "4.6.0.py": script.replace('return ["rewrite docs/notes.md"] if', 'return ["open"] if True or')}
        package(new, "4.6.0", broken, 2, owners)
        update("apply", "migration 4.6.0 left open changes")
        if dirty_files(root) or command("git", "rev-parse", "HEAD") != start:
            fail("setup_update selftest: a failed migration changed the project")
        package(new, "4.6.0", {name: data for name, data in files.items() if not name.endswith(".md") or name == "AGENTS.md"}, 2, owners)
        write(root / ".git/fail", "")
        update("apply", "tools.check failed")
        if dirty_files(root) != ["foreign.txt"] or command("git", "rev-parse", "HEAD") != start or not (root / rules).is_file():
            fail("setup_update selftest: a failed check keeps a migration commit or removes foreign work")
        for name in ("foreign.txt", ".git/fail", ".git/checks"):
            (root / name).unlink()
        package(new, "4.6.0", files, 2, owners)
        topic = root.parent / "topic"
        command("git", "worktree", "add", "-qb", "topic", topic)
        command(sys.executable, "-B", "-m", "tools.setup_update", "apply", "--target", topic, "--base", old, "--zip", new, expected="run the update in the main repository", cwd=ROOT)
        write(topic / "AGENTS.md", "staged\n")
        command("git", "add", "AGENTS.md", cwd=topic)
        write(topic / "AGENTS.md", "unstaged\n")
        state = [command("git", *args, cwd=topic) for args in (("branch", "--show-current"), ("rev-parse", "HEAD"), ("status", "--porcelain"), ("show", ":AGENTS.md"))]
        for action in ("diff", "apply"):
            update(action)
            if state != [command("git", *args, cwd=topic) for args in (("branch", "--show-current"), ("rev-parse", "HEAD"), ("status", "--porcelain"), ("show", ":AGENTS.md"))] or read(topic / "AGENTS.md") != "unstaged\n":
                fail(f"setup_update selftest: {action} changed the worktree of another branch")
        subjects =command("git", "log", "--format=%s", f"{start.strip()}..HEAD").splitlines()
        state = lock((root / LOCK).read_bytes())
        if subjects != ["Setup updated: 4.6.0", "Setup migration: 4.6.0"] or state["version"] != "4.6.0" or state.get("pending") != "4.5.0":
            fail(f"setup_update selftest: expected one commit per version and a pending lock, got {subjects} {state}")
        if (root / rules).exists() or (root / moved).read_bytes() != b"zero\none\ntwo\nthree\nfour\n":
            fail("setup_update selftest: the merge lost an edit of a moved file")
        if (root / "CHANGELOG.md").exists() or (root / "docs/notes.md").read_bytes() != b"See docs/design/IDEAS.md.\n":
            fail("setup_update selftest: the migration script left a change open")
        if read(root / ".git/checks").split() != ["sizes", "--since", command("git", "rev-parse", "HEAD~1").strip()]:
            fail("setup_update selftest: an update with a pending migration defers the full check")
        for action in ("check", "diff", "apply"):
            update(action, "pending migration 4.5.0")
        write(root / "docs/notes.md", "See docs/IDEAS.md.\n")
        update("resolve", "migration 4.5.0 step 1")
        if lock((root / LOCK).read_bytes()).get("pending") != "4.5.0":
            fail("setup_update selftest: a failed verification keeps the pending field")
        write(root / LOCK, read(root / LOCK) + "\n")
        update("resolve", "differs from its commit")
        command("git", "checkout", "--", LOCK)
        write(root / "docs/notes.md", "See docs/design/IDEAS.md after the repair.\n")
        update("resolve")
        if (root / LOCK).read_bytes() != zipfile.ZipFile(new).read(LOCK) or dirty_files(root):
            fail("setup_update selftest: resolve keeps the pending field or leaves work uncommitted")
        if command("git", "log", "-1", "--format=%s").strip() != "Setup migration resolved: 4.5.0" or read(root / ".git/checks").splitlines()[-1] != "":
            fail("setup_update selftest: resolve commits under the version")
        update("resolve", "no migration is pending")
