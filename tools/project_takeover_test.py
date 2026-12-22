import subprocess
import sys
import tempfile
from pathlib import Path

from tools import plan_create
from tools._lib import ROOT, fail, read, write, write_bytes
from tools.progress import progress_text
from tools.recovery_test import BINDINGS
from tools.setup_archive import LOCK, MANIFEST, manifest, owner
from tools.setup_update import generated
from tools.setup_finding_test import check_permissions
from tools.setup_update_test import package


def selftest():
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder) / "sample"
        root.mkdir()
        archive = root.parent / "release.zip"
        rules = manifest((ROOT / MANIFEST).read_bytes())
        files = {}
        for pattern in ("tools/*.py", "tools/providers/*.py", "tools/wiki/*", "tools/vale/styles/Project/*.yml", "tools/PROVIDER.md",
                        ".vale.ini", ".gitignore", ".gitattributes", "docs/.ignore", ".agents/skills/project-init/*.md", ".agents/hooks.yaml",
                        ".agents/source/agents/*.md", "docs/rulesets/*.md",
                        "docs/ARCHITECTURE.md", "docs/LICENSES.md", "vendor/mermaid.min.js"):
            for path in ROOT.glob(pattern):
                name = path.relative_to(ROOT).as_posix()
                if path.is_file() and owner(rules, name) in ("setup", "project", "mixed"):
                    files[name] = path.read_bytes()
        files.update({
            "AGENTS.md": "# Agent instructions\n\n## Project\nNot initialized.\n", "README.md": "# Starter\n",
            ".agents/mcp.yaml": "[]\n", "docs/MEMORY.md": "",
            "docs/milestones/PROGRESS.md": progress_text([]), "docs/wiki/start/seed.md": "# Seed\n",
        })
        files["tools/providers/claude.py"] += b'\nASK_RULES.append("Bash(example)")\n'
        edits = {name: (None, data.encode() if isinstance(data, str) else data) for name, data in files.items()}
        files.update(generated(root, set(), rules, edits))
        files[".claude/stale.json"] = "{}\n"
        package(archive, "1.0.0", files)

        def command(*args, cwd=None, error=""):
            result = subprocess.run(args, cwd=cwd or root, capture_output=True, encoding="utf-8", errors="replace")
            output = result.stdout + result.stderr
            if (result.returncode != 0) != bool(error) or error not in output:
                fail(f"takeover selftest: {args[:5]} expected {error or 'success'}, got {output[-1800:]}")
            return output.strip() if error else result.stdout.strip()

        def run(action, *args, error=""):
            return command(sys.executable, "-B", "-m", "tools.project_takeover", action, "--target", root, "--zip", archive,
                           *args, cwd=ROOT, error=error)

        def save():
            command("git", "add", "-A")
            command("git", "commit", "-qm", "Product")

        def start():
            command("git", "init", "-qb", "main")
            for key, value in (("user.name", "Test"), ("user.email", "test@example.invalid"), ("commit.gpgsign", "false"),
                               ("core.autocrlf", "false"), ("core.excludesFile", str(root / ".git/info/exclude"))):
                command("git", "config", key, value)

        start()
        preserved = {
            "README.md": "# Atlas\n", "src/route.sample": "pass\n", "prototypes/route.sample": "preview\n",
            "docs/design/early.md": "# Route concept\n", "docs/design/contract.md": "# Route format\n",
            "docs/wiki/README.md": "# Atlas\n\n[Route](atlas/route.md)\n", "docs/wiki/index.html": "<html>Atlas</html>\n",
            "docs/wiki/atlas/route.md": "# Route\n\n![Map](../assets/map.svg)\n", "docs/wiki/assets/map.svg": "<svg/>\n",
            "evaluate.py": "print('route')\n", ".agents/skills/atlas/SKILL.md": "---\nname: atlas\ndescription: Check the atlas\n---\n",
        }
        for name, value in preserved.items():
            write(root / name, value)
        write(root / "AGENTS.md", "Old workflow")
        write(root / ".gitignore", "private/\n.codex/config.toml\n")
        write(root / ".gitattributes", "*.sample filter=sample\n")
        write(root / "workflow.py", "assert open('src/route.sample').read().strip() == 'pass'\n")
        save()
        command("git", "switch", "-qc", "unfinished")
        write(root / "pending", "work")
        save()
        command("git", "switch", "-q", "main")
        write(root / ".codex/config.toml", "private")
        write(root / "private/local", "keep")
        write(root / "other", "untracked")
        write_bytes(root / "tools/check.py", b"\x00\xff\r\n")
        command("git", "add", "tools/check.py")
        hook = root / ".git/hooks/pre-commit"
        write(hook, "#!/bin/sh\necho ran > .git/hook-ran\n")
        hook.chmod(0o755)
        command("git", "config", "filter.sample.clean", "echo ran > .git/filter-ran; cat")
        write(root / "src/route.sample", "fail\n")
        output = run("preview", error="collision: AGENTS.md")
        for message in ("unmerged unfinished", "staged change: tools/check.py", "ignored release path: .codex/config.toml", "dirty worktree: other"):
            if message not in output:
                fail(f"takeover selftest missing {message}")
        if (root / ".git/filter-ran").exists() or read(root / ".codex/config.toml") != "private":
            fail("inventory executed a filter or replaced a private file")
        command("git", "config", "--unset", "filter.sample.clean")
        command("git", "config", "core.hooksPath", ".unused")
        (root / ".codex/config.toml").unlink()
        write(root / ".gitignore", "private/\n")
        write(root / "src/route.sample", "pass\n")
        save()
        options = ("--keep-branch", "unfinished", "--replace", "AGENTS.md", "--replace", "tools/check.py", "--remove", "workflow.py")
        index = (root / ".git/index").stat().st_mtime_ns
        digest = run("preview", *options).split()[-1]
        approved = (*options, "--approve", digest)
        run("apply", *options, "--approve", "declined", error="approval does not match")
        original = archive.read_bytes(), archive.with_suffix(".sha256").read_bytes()
        package(archive, "1.0.1", files)
        run("apply", *approved, error="approval does not match")
        write_bytes(archive, original[0])
        write_bytes(archive.with_suffix(".sha256"), original[1])
        if command("git", "tag") or (root / ".git/index").stat().st_mtime_ns != index or (root / LOCK).exists():
            fail("preview or refusal changed the target")
        write(root / "late", "dirty")
        run("apply", *approved, error="dirty worktree: late")
        save()
        run("apply", *approved, error="approval does not match")
        command("git", "tag", "template-takeover", "unfinished")
        run("preview", *options, error="conflicting refs/tags/template-takeover")
        if command("git", "rev-parse", "template-takeover") != command("git", "rev-parse", "unfinished"):
            fail("takeover moved an existing tag")
        command("git", "tag", "-d", "template-takeover")
        baseline = command("git", "rev-parse", "HEAD")
        approved = (*options, "--approve", run("preview", *options).split()[-1])
        command("git", "tag", "template-takeover")
        write(root / "AGENTS.md", files["AGENTS.md"])
        temporary = root / "tools/check.py.tmp"
        write(temporary, "unidentified partial file")
        run("apply", *approved, error="temporary file collision: tools/check.py")
        temporary.rename(root.parent / "saved.tmp")
        if read(root.parent / "saved.tmp") != "unidentified partial file":
            fail("takeover discarded a temporary file")
        run("apply", *approved)
        write(root / ".claude/settings.local.json", "{}\n")
        run("apply", *approved, error="approval does not match")
        (root / ".claude/settings.local.json").unlink()
        run("apply", *approved)
        if (root / ".git/hook-ran").exists() or not hook.exists() or (root / "workflow.py").exists() or read(root / "private/local") != "keep":
            fail("takeover changed hooks, ran a hook, lost local settings or missed a removal")
        if (root / "docs/wiki/start/seed.md").exists() or not (root / ".claude/skills/atlas/SKILL.md").exists():
            fail("takeover mixed wiki seeds or missed the local skill")
        if "Bash(example)" not in read(root / ".claude/settings.json") or (root / ".claude/stale.json").exists():
            fail("takeover mixed provider outputs from different generators")
        check_permissions(root)
        write(root / "domain_check.py", command("git", "show", "template-takeover:workflow.py") + "\n")
        write(root / "docs/design/PROJECT.md", "# Atlas\n\nUse the route format in contract.md.\n")
        write(root / "AGENTS.md", "# Instructions\n\n## Project\nAtlas maps routes.\n")
        code = root / "docs/rulesets/CODE_RULES.md"
        write(code, read(code).replace("\n## Project rules", "| Sample | fmt | lint | snake | src | src |\n\n## Project rules"))
        test = root / "docs/rulesets/TEST_RULES.md"
        write(test, read(test) + "| runner | src |\n")
        write(root / "tools/project.toml", 'wiki = "off"\n' + BINDINGS.replace("[commands]", '[commands]\ndomain = "python domain_check.py"'))
        paths = [line.split(maxsplit=1)[1] for line in command("git", "status", "--porcelain", "--untracked-files=all").splitlines()]
        write(root / "unrelated", "do not commit")
        tool = (sys.executable, "-B", "-m")
        command(*tool, "tools.project", "init", *paths)
        status = command("git", "status", "--porcelain")
        if status != "?? unrelated":
            fail(f"initialization captured an unrelated edit or missed a reviewed file: {status}")
        (root / "unrelated").unlink()
        command(*tool, "tools.test", "domain")
        upgrade = root.parent / "upgrade.zip"
        package(upgrade, "1.0.1", {**files, "tools/new.py": ""})
        topic = root.parent / "topic"
        command("git", "worktree", "add", "-qb", "topic", topic)
        inputs = ("--base", archive, "--zip", upgrade)
        command(*tool, "tools.setup_update", "apply", *inputs, cwd=topic, error="run the update in the main repository")
        write(topic / "README.md", "staged\n")
        command("git", "add", "README.md", cwd=topic)
        write(topic / "README.md", "unstaged\n")
        before = command("git", "rev-parse", "HEAD")
        for action in ("diff", "apply"):
            result = command(*tool, "tools.setup_update", action, *inputs, "--target", root, cwd=ROOT)
            if action == "diff" and ("add tools/new.py" not in result or (root / "tools/new.py").exists()):
                fail("setup update missed or applied the preview")
            if (command("git", "branch", "--show-current", cwd=topic) != "topic"
                    or command("git", "rev-parse", "HEAD", cwd=topic) != before
                    or command("git", "status", "--porcelain", cwd=topic) != "MM README.md"
                    or command("git", "show", ":README.md", cwd=topic) != "staged"
                    or read(topic / "README.md") != "unstaged\n"):
                fail(f"setup update {action} changed the topic worktree")
        if not (root / "tools/new.py").exists() or command("git", "status", "--porcelain"):
            fail("setup update did not commit the new file on main")
        check_permissions(root)
        run("preview", error="installed setup")
        command(*tool, "tools.milestone_create", "draft", "route")
        draft = root / "docs/milestones/M001-route.md"
        write(draft, read(draft).replace("## Goal\n", "## Goal\nVerify routes on a device.\n").replace("\n## Bugs", "| F01 | Verify routes | update | MANUAL device | | open |\n\n## Bugs"))
        message = command(*tool, "tools.milestone_create", "commit", "M001")
        if not all(item in message for item in ("[check_package]", "[start_script]", "project-update")):
            fail(f"missing manual package guidance: {message}")
        command(*tool, "tools.milestone_create", "open", "M001")
        command(*tool, "tools.plan_create", "start", "feature", "route")
        plan = root / "docs/plans/M001-P001-route/plan.md"
        text = read(plan).replace("features: []", "features: [F01]").replace("security:\nsecurity_reason:", "security: skip\nsecurity_reason: The plan reads no outside data.").replace("\n\n## Fix", "\n| S01 | F01 | Verify routes | COMMAND domain passes | none | standard | I01 |\n\n## Fix")
        write(plan, text + "- COMMAND domain passes\n")
        write(plan.parent / plan_create.IMPLEMENTATION, plan_create.implementation_text(plan_create.SAMPLE_ROWS))
        command(*tool, "tools.plan_create", "commit", error="[check_package]")
        bindings = root / "tools/project.toml"
        write(bindings, read(bindings) + """
[start_script]
windows = "bat"
linux = "sh"
macos = "sh"
[check_package]
build = "domain"
agent_port = 47800
settle_seconds = 1
files = { device = "src/route.sample" }
programs = { device = "device" }
""")
        command(*tool, "tools.project", "update", "tools/project.toml")
        command(*tool, "tools.plan_create", "commit")
        if "M001" not in command(*tool, "tools.progress", "status") or command("git", "rev-parse", "template-takeover") != baseline:
            fail("unexpected history after an upgrade and milestone")
        for name, value in preserved.items():
            if read(root / name) != value:
                fail(f"takeover lost {name}")

        root = root.parent / "fresh"
        root.mkdir()
        start()
        write(root / "src/data", "product\n")
        save()
        baseline = command("git", "rev-parse", "HEAD")
        hook = root / ".git/hooks/pre-commit"
        custom = "#!/bin/sh\nexit 1\n"
        write(hook, custom)
        approved = ("--approve", run("preview").split()[-1])
        run("apply", *approved)
        if command("git", "rev-parse", "template-takeover") != baseline or not (root / "docs/wiki/start/seed.md").exists():
            fail("takeover missed the tag or initial wiki")
        linked = root.parent / "linked"
        command("git", "worktree", "add", "-qb", "linked", linked)
        write(linked / "other", "work\n")
        run("apply", *approved, error="resolve linked worktrees")
        if read(linked / "other") != "work\n":
            fail("takeover disturbed a linked worktree")
        command(*tool, "tools.setup", "hooks", error="preserve the existing pre-commit")
        if read(hook) != custom:
            fail("setup replaced a project hook")
        integrated = "#!/bin/sh\ngit --version || exit 1\nexec python -m tools.check --staged\n"
        write(hook, integrated)
        command(*tool, "tools.setup", "hooks")
        if read(hook) != integrated:
            fail("setup replaced an integrated hook")
        command("git", "-C", linked, "switch", "-qc", "old-project")
        write(root / ".git/hooks/post-checkout", "#!/bin/sh\n[ -f tools/build_wiki_bundle.py ] && python -m tools.build_wiki_bundle >/dev/null\n")
        command(*tool, "tools.setup", "hooks")
        command("git", "-C", linked, "switch", "-q", "linked")

        source = root
        root = root.parent / "with-module"
        root.mkdir()
        start()
        write(root / "tools/project.toml", 'name = "product"\n')
        write(root / "tools/setup.py", "print('install')\n")
        write(root / "tools/provider.py", "print('provider')\n")
        save()
        output = run("preview", error="collision: tools/project.toml")
        if "collision: tools/setup.py" not in output or "collision: tools/provider.py" not in output or command("git", "status", "--porcelain"):
            fail("takeover missed an unrelated tool or changed the project")
        command("git", "mv", "tools/project.toml", "product.toml")
        module = root / "modules/atlas"
        command("git", "-c", "protocol.file.allow=always", "submodule", "add", "-q", source.as_posix(), "modules/atlas")
        save()
        options = ("--replace", "tools/setup.py", "--replace", "tools/provider.py")
        command("git", "config", "submodule.modules/atlas.ignore", "all")
        command("git", "config", "filter.atlas.clean", "echo ran > filter-ran; cat", cwd=module)
        write(root / ".git/modules/modules/atlas/info/attributes", "src/data filter=atlas\n")
        approved = (*options, "--approve", run("preview", *options).split()[-1])
        index = root / ".git/modules/modules/atlas/index"
        timestamp = index.stat().st_mtime_ns
        write(module / "src/data", "unfinished\n")
        run("apply", *approved, error="dirty worktree: modules/atlas")
        if (module / "filter-ran").exists() or index.stat().st_mtime_ns != timestamp or read(module / "src/data") != "unfinished\n":
            fail("takeover ran a submodule filter or modified the submodule")
        command("git", "config", "--unset", "filter.atlas.clean", cwd=module)
        command("git", "-c", "user.name=Test", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", "commit", "-qam", "Module", cwd=module)
        run("apply", *approved, error="dirty worktree: modules/atlas")
        command("git", "add", "modules/atlas")
        run("apply", *approved, error="staged change: modules/atlas")
        if command("git", "tag") or (root / LOCK).exists():
            fail("takeover applied a stale approval")
        save()
        run("apply", *options, "--approve", run("preview", *options).split()[-1])
        if read(root / "product.toml") != 'name = "product"\n' or read(module / "src/data") != "unfinished\n":
            fail("takeover lost product data")
    print("project_takeover selftest passed")
