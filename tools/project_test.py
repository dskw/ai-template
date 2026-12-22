import hashlib
import json
import sys
import tempfile
from pathlib import Path

from tools import plan_create, project
from tools._lib import MILESTONES, ROOT, fail, read, run, write, write_bytes
from tools.environment_test import TOOLS
from tools.progress import progress_text
from tools.recovery_test import BINDINGS
from tools.setup_archive import LOCK, REPOSITORY


def selftest():
    folder = MILESTONES / "tmp"
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        root = Path(temp)
        readme = root / "README.md"
        template = read(ROOT / "README.md") if (ROOT / "README.md").is_file() else "# Template\n"
        digest = hashlib.sha256(template.encode()).hexdigest()
        if project.readme_action(root) != "create":
            fail("project selftest: missing README")
        write(readme, template)
        if project.readme_action(root) != "keep":
            fail("project selftest: existing README without release metadata")
        write(root / LOCK, f'schema = 1\nrepository = "{REPOSITORY}"\nversion = "1.0.0"\nrevision = "{"a" * 40}"\nreadme_sha256 = "{digest}"\n')
        write(readme, template + "\nProject notes\n")
        if project.readme_action(root) != "keep":
            fail("project selftest: edited template")
        write_bytes(readme, template.replace("\n", "\r\n").encode())
        if project.readme_action(root) != "replace":
            fail("project selftest: template with Windows line endings")

        watch = root / "docs/milestones/tmp"
        write(watch / "sitecustomize.py", """import sys

def audit(event, args):
    if event in ("socket.connect", "socket.getaddrinfo") or event == "subprocess.Popen" and "pip" in args[1]:
        raise RuntimeError("Unexpected network or installation activity")

def profile(frame, event, result):
    if event == "call" and frame.f_code.co_name in ("inventory", "restore") and frame.f_globals.get("__name__") == "tools.environment":
        raise RuntimeError("Unexpected project environment discovery")

sys.addaudithook(audit)
sys.setprofile(profile)
""")

        def command(*args, cwd=root):
            code, output = run(list(args) if len(args) > 1 else args[0], cwd=cwd, env={"PYTHONPATH": str(watch)})
            if code:
                fail(f"project selftest: {args}\n{output}")
            return output.strip()

        for pattern in ("tools/*.py", "tools/providers/*.py", "tools/wiki/*", "tools/vale/styles/Project/*.yml", "tools/PROVIDER.md",
                        ".vale.ini", ".gitignore", ".gitattributes", "docs/.ignore", ".agents/skills/project-init/*.md", ".agents/hooks.yaml",
                        ".agents/source/agents/*.md", "docs/rulesets/*.md",
                        "docs/ARCHITECTURE.md", "docs/LICENSES.md", "docs/wiki/assets/*", "docs/wiki/index.html", "vendor/mermaid.min.js"):
            for path in ROOT.glob(pattern):
                if path.is_file():
                    write_bytes(root / path.relative_to(ROOT), path.read_bytes())
        write(root / ".agents/mcp.yaml", "[]\n")
        write(root / "docs/MEMORY.md", "")
        write(root / "docs/milestones/PROGRESS.md", progress_text([]))
        write(root / "docs/design/PROJECT.md", "# Hilltop Atlas\n")
        write(root / "docs/wiki/README.md", "# Hilltop Atlas\n\nSee the [glossary](start/glossary.md).\n")
        write(root / "docs/wiki/start/glossary.md", "# Glossary\n\n| Term | Meaning |\n|---|---|\n")
        write(root / "docs/wiki/_sidebar.md", "- [Overview](/README.md)\n- [Glossary](/start/glossary.md)\n")
        write(root / "docs/WIKI_PLAN.md", "# Wiki page plan\n\n## Pages\n| Page | Type | Questions |\n|---|---|---|\n| README.md | overview | |\n| start/glossary.md | glossary | |\n")
        viewer = root / "docs/wiki/index.html"
        custom = read(viewer) + "<!-- Project viewer -->\n"
        write(viewer, custom)
        summary = "Hilltop Atlas maps trails."
        write(root / "AGENTS.md", f"# Instructions\n\n## Project\n{summary}\n\n## Conventions\nOther rules.\n")
        code = root / "docs/rulesets/CODE_RULES.md"
        write(code, read(code).replace("\n## Project rules", "| Sample | fmt | lint | snake | src | src |\n\n## Project rules"))
        test = root / "docs/rulesets/TEST_RULES.md"
        write(test, read(test) + "| runner | src |\n")
        bindings = root / "tools/project.toml"
        write(bindings, BINDINGS.replace('["Route"]', '["Hilltop Atlas", "Trailhead"]') + TOOLS)
        command("git", "init", "-qb", "main")
        for key, value in (("user.name", "Setup"), ("user.email", "test@example.invalid"), ("commit.gpgsign", "false"),
                           ("core.hooksPath", ".no-hooks"), ("core.excludesFile", ".gitignore")):
            command("git", "config", key, value)
        tool = (sys.executable, "-B", "-m", "tools.project")
        command(*tool, "check")
        if command(*tool, "readme") != "replace README.md" or read(readme) != template:
            fail("project selftest: preview changed the README or missed the template")
        command(*tool, "init")
        if read(viewer) != custom or "Hilltop Atlas" not in read(root / "docs/wiki/assets/pages.js"):
            fail("project selftest: initialization did not preserve the viewer and refresh its pages")
        saved = command("git", "show", "HEAD:README.md")
        if not saved.startswith("# Hilltop Atlas\n\n" + summary) or "Other rules." in saved or "docs/wiki/README.md" not in saved:
            fail("project selftest: missing or incorrect project README in the initialization commit")
        write(readme, saved + "\n\nProject notes\n")
        write(bindings, read(bindings).replace("Hilltop Atlas", "Summit Atlas"))
        command(*tool, "update", "tools/project.toml")
        if read(readme) != saved + "\n\nProject notes\n" or command("git", "show", "HEAD:README.md") != saved:
            fail("project selftest: update changed or committed local README edits")
        for group in json.loads(read(root / ".codex/hooks.json"))["hooks"]["SessionStart"]:
            for hook in group["hooks"]:
                command(hook["command"])
        python = (sys.executable, "-B", "-m")
        command(*python, "tools.progress", "status")
        command(*python, "tools.test", "--selftest")
        command(*python, "tools.milestone_create", "draft", "route")
        path = root / "docs/milestones/M001-route.md"
        write(path, read(path).replace("## Goal\n", "## Goal\nDraw a route.\n").replace("\n\n## Bugs", "\n| F01 | Draw route | new | TEST route passes | | open |\n\n## Bugs"))
        command(*python, "tools.milestone_create", "commit", "M001")
        command(*python, "tools.milestone_create", "open", "M001")
        command(*python, "tools.plan_create", "start", "feature", "route")
        path = root / "docs/plans/M001-P001-route/plan.md"
        text = read(path).replace("features: []", "features: [F01]").replace("security:\nsecurity_reason:", "security: skip\nsecurity_reason: The plan reads no outside data.").replace("\n\n## Fix", "\n| S01 | F01 | Draw route | TEST route passes | none | deep | I01 |\n\n## Fix")
        write(path, text + "- TEST route passes\n")
        write(path.parent / plan_create.IMPLEMENTATION, plan_create.implementation_text(plan_create.SAMPLE_ROWS))
        command(*python, "tools.plan_create", "commit")
        command(*python, "tools.step_close", "start", "S01", cwd=root / ".worktrees/M001-P001")
    print("project selftest passed")
