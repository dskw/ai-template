import hashlib
import sys
import tempfile
from pathlib import Path

from tools import project
from tools._lib import MILESTONES, ROOT, fail, read, run, write, write_bytes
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

        def command(*args):
            code, output = run(list(args), cwd=root)
            if code:
                fail(f"project selftest: {args}\n{output}")
            return output.strip()

        for pattern in ("tools/*.py", "tools/providers/*.py", "tools/wiki/*", "tools/vale/styles/Project/*.yml", "tools/PROVIDER.md",
                        ".vale.ini", ".gitignore", ".gitattributes", ".agents/skills/project-init/*.md", ".agents/hooks.yaml",
                        ".agents/source/agents/*.md", "docs/*_CONVENTIONS.md", "docs/PROJECT_RULES.md", "docs/REVIEW.md",
                        "docs/ARCHITECTURE.md", "docs/LICENSES.md", "docs/wiki/assets/*", "docs/wiki/index.html"):
            for path in ROOT.glob(pattern):
                if path.is_file():
                    write_bytes(root / path.relative_to(ROOT), path.read_bytes())
        write(root / ".agents/mcp.yaml", "[]\n")
        write(root / "docs/MEMORY.md", "")
        write(root / "docs/milestones/PROGRESS.md", progress_text([]))
        write(root / "docs/design/PROJECT.md", "# Hilltop Atlas\n")
        write(root / "docs/wiki/README.md", "# Hilltop Atlas\n")
        write(root / "docs/wiki/_sidebar.md", "- [Overview](/README.md)\n")
        summary = "Hilltop Atlas maps trails."
        write(root / "AGENTS.md", f"# Instructions\n\n## Project\n{summary}\n\n## Conventions\nOther rules.\n")
        code = root / "docs/CODE_CONVENTIONS.md"
        write(code, read(code).replace("\n## Project rules", "| Sample | fmt | lint | snake | src | src |\n\n## Project rules"))
        test = root / "docs/TEST_CONVENTIONS.md"
        write(test, read(test) + "| runner | src |\n")
        bindings = root / "tools/project.toml"
        write(bindings, BINDINGS.replace('["Route"]', '["Hilltop Atlas", "Trailhead"]'))
        command("git", "init", "-qb", "main")
        for key, value in (("user.name", "Setup"), ("user.email", "test@example.invalid"), ("commit.gpgsign", "false"), ("core.hooksPath", ".no-hooks")):
            command("git", "config", key, value)
        tool = (sys.executable, "-B", "-m", "tools.project")
        command(*tool, "check")
        if command(*tool, "readme") != "replace README.md" or read(readme) != template:
            fail("project selftest: preview changed the README or missed the template")
        command(*tool, "init")
        saved = command("git", "show", "HEAD:README.md")
        if not saved.startswith("# Hilltop Atlas\n\n" + summary) or "Other rules." in saved or "docs/wiki/README.md" not in saved:
            fail("project selftest: missing or incorrect project README in the initialization commit")
        write(readme, saved + "\n\nProject notes\n")
        write(bindings, read(bindings).replace("Hilltop Atlas", "Summit Atlas"))
        command(*tool, "update", "tools/project.toml")
        if read(readme) != saved + "\n\nProject notes\n" or command("git", "show", "HEAD:README.md") != saved:
            fail("project selftest: update changed or committed local README edits")
    print("project selftest passed")
