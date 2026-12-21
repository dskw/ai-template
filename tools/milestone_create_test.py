import subprocess
import sys
import tempfile
from pathlib import Path

from tools import milestone_create, plan_create, project, setup_update
from tools._lib import PROBLEM_HEADER, ROOT, fail, read, row_errors, table_lines, write, write_bytes
from tools.recovery_test import BINDINGS


def selftest():
    errors = []
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)

        def git(*args):
            result = subprocess.run(["git", *args], cwd=root, capture_output=True, encoding="utf-8", errors="replace")
            if result.returncode:
                fail(f"milestone_create selftest: git {args}\n{result.stdout}{result.stderr}\n" + "\n".join(errors))
            return result.stdout.strip()

        def tool(name, *args, refused=""):
            result = subprocess.run([sys.executable, "-B", "-m", "tools." + name, *args], cwd=root, capture_output=True, encoding="utf-8", errors="replace")
            output = result.stdout + result.stderr
            if bool(result.returncode) != bool(refused) or refused not in output:
                errors.append(f"{name} {args}: expected {refused or 'success'}, got {output.strip()}")
            return output

        def check(name, ok):
            if not ok:
                errors.append(name)

        def save(title):
            git("add", "-A")
            git("-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", "commit", "-qm", title)

        def draft(name):
            tool("milestone_create", "draft", name)
            path = next((root / "docs/milestones").glob(f"M*-{name}.md"))
            write(path, read(path).replace("## Goal\n", "## Goal\nDraw a route.\n").replace("\n\n## Bugs", "\n| F01 | Draw route | new | TEST route passes | | open |\n\n## Bugs"))
            tool("milestone_create", "commit", path.name[:4])

        def drafts():
            return [line.split()[2] for line in tool("progress", "status").splitlines() if line.startswith("draft milestone")]

        for pattern in ("tools/*.py", "tools/providers/*.py"):
            for path in ROOT.glob(pattern):
                write_bytes(root / path.relative_to(ROOT), path.read_bytes())
        write(root / "tools/project.toml", BINDINGS)
        write(root / ".gitignore", "__pycache__/\n")
        write(root / "docs/milestones/PROGRESS.md", "")
        for name in ("AGENTS.md", "docs/LICENSES.md", "docs/design/PROJECT.md", ".agents/mcp.yaml"):
            write(root / name, "Route\n")
        for name in ("REVIEW_RULES", "WRITING_RULES"):
            write(root / f"docs/rulesets/{name}.md", read(ROOT / f"docs/rulesets/{name}.md"))
        write(root / "docs/rulesets/CODE_RULES.md", "## Languages\n" + "\n".join(table_lines(project.LANGUAGE_HEADER, [dict.fromkeys(project.LANGUAGE_HEADER, "Sample")])))
        write(root / "docs/rulesets/TEST_RULES.md", "## Test runner\n| Runner | Support folder |\n|---|---|\n| runner | src |\n")
        git("init", "-qb", "main")
        for key, value in (("user.name", "t"), ("user.email", "t@t"), ("commit.gpgsign", "false"), ("core.hooksPath", ".no-hooks")):
            git("config", key, value)
        save("Start")
        tool("progress")
        save("Progress")
        for name in ("alpha", "beta", "gamma"):
            draft(name)
        check("drafts without an order stand in id order", drafts() == ["M001", "M002", "M003"])
        write(root / "docs/milestones/PROGRESS.md", "")
        check("a PROGRESS.md without rows opens by lowest id", drafts() == ["M001", "M002", "M003"])
        tool("progress")
        tool("milestone_create", "order", "M002", "M001", refused="lacks the drafts M003")
        tool("milestone_create", "order", "M001", "M001", "M002", "M003", refused="duplicate id: M001")
        tool("milestone_create", "order", "M001", "M002", "M003", "M009", refused="M009 is no milestone")
        old = root / "docs/milestones/archive/M004-old.md"
        write(old, milestone_create.TEMPLATE.format(id="M004", name="old", date="2026-01-01", title="Old").replace("status: draft", "status: closed").replace("closed:", "closed: 2026-01-02"))
        tool("milestone_create", "order", "M004", "M001", "M002", "M003", refused="M004 is archived")
        old.unlink()
        tool("milestone_create", "order", "M003", "M001", "M002")
        check("order sets the opening order", drafts() == ["M003", "M001", "M002"])
        tool("milestone_create", "open")
        check("open takes the first of the order, not the lowest id", git("branch", "--show-current") == "milestone/M003-gamma")
        tool("milestone_create", "order", "M003", "M001", "M002", refused="M003 is open")
        write(root / ".git/info/exclude", ".worktrees/\n")
        tool("team", "open", "side")
        check("the status of the main repository lists an open team work", "team work side: no plan binds it" in tool("progress", "status"))
        tool("milestone_close", refused="close or drop each team work first: side")
        tool("team", "drop", "side")
        check("the status has no team work after its drop", "team work" not in tool("progress", "status"))
        branch_head = git("rev-parse", "HEAD")
        plan = root / "docs/plans/M003-P001-route/plan.md"
        write(plan, plan_create.TEMPLATE.format(id="M003-P001", title="Route", milestone="M003", type="feature", field="features").replace("draft", "in progress"))
        save("Plan created: M003-P001")
        tool("milestone_create", "park", "M003", refused="plans M003-P001 belong to M003")
        git("rm", "-rq", "docs/plans")
        save("Plan removed")
        branch_head = git("rev-parse", "HEAD")
        tool("milestone_create", "park", "M001", refused="M001 is not the open milestone")
        write(root / "docs/IDEAS.md", "kept\n")
        save("Idea removed")
        branch_head = git("rev-parse", "HEAD")
        tool("milestone_create", "park", "M003")
        check("park leaves the branch with its commits", git("rev-parse", "milestone/M003-gamma~1") == branch_head)
        check("park brings each commit of the branch to the main branch", read(root / "docs/IDEAS.md") == "kept\n")
        check("a parked branch blocks no update", setup_update.preflight(root, False) == git("rev-parse", "HEAD"))
        check("a row of a round above a lowered cap stays readable", not any("D1003" in e for e in row_errors(dict.fromkeys(PROBLEM_HEADER, "x") | {"ID": "N01", "Step": "S01", "Round": "7"})))
        check("a round that is no number fails", any("D1003" in e for e in row_errors(dict.fromkeys(PROBLEM_HEADER, "x") | {"ID": "N01", "Step": "S01", "Round": "0"})))
        check("park returns to the main branch", git("branch", "--show-current") == "main")
        check("the parked milestone is a draft in the first place", drafts() == ["M003", "M001", "M002"])
        check("the parked milestone is a draft on the branch", "status: draft" in git("show", "milestone/M003-gamma:docs/milestones/M003-gamma.md"))
        draft("delta")
        write(root / "src/later.txt", "later\n")
        save("Later work of the main branch")
        tool("milestone_create", "open")
        check("the reopened branch holds the later work of the main branch", (root / "src/later.txt").is_file())
        check("open reuses the kept branch", git("branch", "--show-current") == "milestone/M003-gamma")
        check("the reopened milestone is open", "status: open" in read(root / "docs/milestones/M003-gamma.md"))
        check("the reopened branch holds the draft of the parked time", (root / "docs/milestones/M004-delta.md").is_file() and drafts() == ["M001", "M002", "M004"])
        tool("milestone_create", "park", "M003")
        tool("milestone_create", "open", "M002")
        check("an explicit id opens that draft", git("branch", "--show-current") == "milestone/M002-beta")
        tool("milestone_create", "remove", "M003")
        check("the removal of a parked draft deletes its branch", "M003" not in git("branch", "--list", "milestone/*"))
    if errors:
        fail("milestone_create selftest failed:\n" + "\n".join(errors))
    print("milestone_create selftest passed")
