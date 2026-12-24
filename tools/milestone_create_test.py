import subprocess
import sys
import tempfile
from pathlib import Path

from tools import fixture, milestone_create, plan_create, project, setup_update
from tools._lib import PROBLEM_HEADER, ROOT, fail, read, row_errors, table_lines, write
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
            result = fixture.call("tools." + name, *args, cwd=root)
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

        def draft(name, acceptance="TEST route passes"):
            tool("milestone_create", "draft", name)
            path = next((root / "docs/milestones").glob(f"M*-{name}.md"))
            write(path, read(path).replace("## Goal\n", "## Goal\nDraw a route.\n").replace("\n\n## Bugs", f"\n| F01 | Draw route | new | {acceptance} | | open |\n\n## Bugs"))
            return tool("milestone_create", "commit", path.name[:4])

        def drafts():
            return [line.split()[2] for line in tool("progress", "status").splitlines() if line.startswith("draft milestone")]

        fixture.share()
        write(root / "tools/project.toml", BINDINGS)
        write(root / ".gitignore", "__pycache__/\n")
        write(root / "docs/milestones/PROGRESS.md", "")
        fixture.copy(root, (".vale.ini", "tools/vale/styles/Project/*.yml"))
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
        draft("alpha")
        message = draft("beta", "MANUAL device")
        check("a draft with a manual check names the missing package bindings", all(item in message for item in ("[check_package]", "[start_script]", "project-update")))
        draft("gamma")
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
        delta = root / "docs/milestones/M004-delta.md"
        write(delta, read(delta).replace("Draw a route.", "Draw a route after M001 F01."))
        tool("milestone_create", "commit", "M004")
        write(root / "docs/research/M003-R01-route.md", "M003 follows M002.\n")
        layers = read(ROOT / "docs/ARCHITECTURE.md") + "- added layer route {} 2026-01-01\n"
        mentions = {"docs/ARCHITECTURE.md": layers.format("M003"), "docs/design/ROUTES.md": "Planned for M001.\n", "docs/plans/archive/notes.md": "Left for M003.\n"}
        for name, text in mentions.items():
            write(root / name, text)
        beta = root / "docs/milestones/M002-beta.md"
        write(beta, read(beta).replace("Draw a route.", "Draw a route before M003.", 1))
        save("Research")
        tool("milestone_create", "renumber")
        check("renumber gives the drafts their ids in the opening order", drafts() == ["M001", "M003", "M004"] and (root / "docs/milestones/M001-gamma.md").is_file())
        check("renumber keeps the open milestone", "status: open" in read(root / "docs/milestones/M002-beta.md"))
        check("renumber rewrites a reference to a feature of a renamed draft", "after M003 F01." in read(delta))
        check("renumber renames a research file and keeps the id of the open milestone", read(root / "docs/research/M001-R01-route.md") == "M001 follows M002.\n")
        found = [read(root / name) for name in mentions] + [line for line in read(beta).split("\n") if "before M" in line][:1]
        check("renumber rewrites the architecture file, a design file and the open milestone, and keeps an archived plan", found[:3] == [layers.format("M001"), "Planned for M003.\n", "Left for M003.\n"] and "before M001." in "".join(found[3:]))
        check("renumber commits its result", not git("status", "--porcelain") and git("log", "-1", "--format=%s") == "Milestones renumbered: M003 M001 M004")
        check("renumber moves the branch of a parked draft", "milestone/M001-gamma" in git("branch", "--list", "milestone/*"))
        check("a second renumber changes nothing", "follow the opening order" in tool("milestone_create", "renumber"))
        tool("milestone_create", "remove", "M001")
        check("the removal of a parked draft deletes its branch", "gamma" not in git("branch", "--list", "milestone/*"))
        tool("plan_create", "start", "feature", "route")
        plan = root / "docs/plans/M002-P001-route/plan.md"
        text = read(plan).replace("features: []", "features: [F01]").replace("security:\nsecurity_reason:", "security: skip\nsecurity_reason: The plan reads no outside data.")
        write(plan, text.replace("\n\n## Fix", "\n| S01 | F01 | Draw route | COMMAND docs_lint passes | none | standard | I01 |\n\n## Fix") + "- COMMAND docs_lint passes\n")
        write(plan.parent / plan_create.IMPLEMENTATION, plan_create.implementation_text(plan_create.SAMPLE_ROWS))
        tool("plan_create", "commit", refused="[check_package]")
        check("a refused plan commit creates no worktree", not (root / ".worktrees/M002-P001").exists())
        check("the progress check passes with a draft plan that no commit holds", "progress ok" in tool("progress", "check"))
        bindings = root / "tools/project.toml"
        write(bindings, read(bindings) + '[start_script]\nwindows = "bat"\nlinux = "sh"\nmacos = "sh"\n[check_package]\nbuild = "docs_lint"\nagent_port = 47800\n'
              'settle_seconds = 1\nfiles = { device = "src/route.sample" }\nprograms = { device = "device" }\n')
        git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "Bind the manual package", "--", "tools/project.toml")
        tool("plan_create", "commit")
        tree = root / ".worktrees/M002-P001"
        result = fixture.call("tools.step_close", "start", "S01", cwd=tree if tree.is_dir() else root)
        check(f"the first step of a committed plan starts in its worktree: {result.stdout}{result.stderr}", result.returncode == 0)
        result = fixture.call("tools.progress", "status", cwd=tree if tree.is_dir() else root)
        check(f"the status of a started step names it: {result.stdout}{result.stderr}", "step S01: in progress" in result.stdout)
    if errors:
        fail("milestone_create selftest failed:\n" + "\n".join(errors))
    print("milestone_create selftest passed")
