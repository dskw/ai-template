import subprocess
import sys
import tempfile
from pathlib import Path

from tools import milestone_create, plan_create, project
from tools._lib import PROGRESS_HEADER, ROOT, fail, read, table_lines, write, write_bytes

BINDINGS = """product_terms = ["Route"]
start_version = "1.0.0"
main_branch = "main"
ci = "none"
test_suite = "runner"
test_command = "runner {name}"
test_run_limit = 10
test_support = "src"
[licenses]
commercial = false
paid = false
held = []
free = []
[[language]]
name = "Sample"
source = ["src"]
tests = ["src"]
extensions = [".sample"]
format = ""
lint = ""
"""


def recovery_cases():
    errors = []
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder) / "main"
        root.mkdir()
        tree = Path(folder) / "M001-P001"

        def command(*args, cwd=tree):
            result = subprocess.run(args, cwd=cwd, capture_output=True, encoding="utf-8", errors="replace")
            if result.returncode:
                fail(f"recovery sample {args}: {result.stderr} {result.stdout}")
            return result.stdout.strip()

        def save(title, cwd=tree):
            command("git", "add", ".", cwd=cwd)
            command("git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", "commit", "-qm", title, cwd=cwd)

        def status(*wanted):
            output = command(sys.executable, "-B", "-m", "tools.progress", "status")
            if any(value not in output for value in wanted):
                errors.append(f"expected {wanted}, got {output}")

        for pattern in ("tools/*.py", "tools/providers/*.py"):
            for path in ROOT.glob(pattern):
                write_bytes(root / path.relative_to(ROOT), path.read_bytes())
        write(root / "tools/project.toml", BINDINGS)
        for name in ("AGENTS.md", "docs/LICENSES.md", "docs/design/PROJECT.md", ".agents/mcp.yaml"):
            write(root / name, "Route\n")
        write(root / "docs/CODE_CONVENTIONS.md", "## Languages\n" + "\n".join(table_lines(project.LANGUAGE_HEADER, [dict.fromkeys(project.LANGUAGE_HEADER, "Sample")])))
        write(root / "docs/TEST_CONVENTIONS.md", "## Test runner\n| Runner | Support folder |\n|---|---|\n| runner | src |\n")
        milestone = milestone_create.TEMPLATE.format(id="M001", name="route", date="2026-01-01", title="Route")
        write(root / "docs/milestones/M001-route.md", milestone.replace("draft", "open").replace("\n\n## Bugs", "\n| F01 | Route | new | TEST route passes | M001-P001 | in progress |\n\n## Bugs"))
        plan = Path("docs/plans/M001-P001-route")
        text = plan_create.TEMPLATE.format(id="M001-P001", title="Route", milestone="M001", type="feature", field="features")
        write(root / plan / "plan.md", text.replace("draft", "in progress").replace("features: []", "features: [F01]").replace("\n\n## Fix", "\n| S01 | F01 | Route | TEST route passes | | deep |\n\n## Fix"))
        write(root / plan / "plan.md", read(root / plan / "plan.md") + "- COMMAND docs_lint passes\n")
        plan_create.skeleton(root / plan)
        row = dict(zip(PROGRESS_HEADER, ("S01", "F01", "open", "", "")))
        write(root / plan / "progress.md", "\n".join(table_lines(PROGRESS_HEADER, [row])) + "\n")
        command("git", "init", "-qb", "milestone/M001-route", cwd=root)
        save("Plan created: M001-P001", root)
        command("git", "worktree", "add", "-qb", "plan/M001-P001", tree, cwd=root)
        status("next step S01", "start S01 before implementation")
        progress = tree / plan / "progress.md"
        problems = tree / plan / "problems.md"
        base = command("git", "rev-parse", "--short=12", "HEAD")
        write(progress, read(progress).replace("open", "in progress"))
        write(problems, read(problems) + f"- step started S01 {base} 2026-01-01\n")
        save("Step started: M001-P001 S01")
        write(tree / "src/route.sample", "route\n")
        status("step S01: in progress", "uncommitted changes", "outside plan records: none")
        save("Add route")
        status("evidence missing", "resume verification")
        evidence = tree / plan / "evidence/S01-test.txt"
        write(evidence, "=== run\nname: route\nexit: 1\noutput:\nfailed\n=== end\n")
        status("failed verification and fix its cause")
        write(evidence, read(evidence) + "=== run\nname: route\nexit: 0\noutput:\nok\n=== end\n")
        status("evidence uncommitted", "before review-step")
        write(problems, read(problems) + "- step reviewed S01 2026-01-01\n")
        save("Step reviewed: M001-P001 S01")
        before = command("git", "rev-parse", "HEAD")
        status("step review round 1 started", "tier: deep", f"start commit: {base}", "verify round 1")
        if command("git", "rev-parse", "HEAD") != before or command("git", "status", "--porcelain") or (tree / plan / "tmp").exists():
            errors.append("status changed Git, the worktree or the temporary folder")
        problem = "| N01 | S01 | 1 | Important | C001 | routes | src | no route | routes | add route | | missing input | | |\n"
        write(problems, read(problems).replace("\n## Records", problem + "\n## Records"))
        save("Problem added")
        status("unanswered problems: N01", "answer the open problems")
        fixed = problem.replace("missing input | | |", "missing input | fixed abc1234 | |")
        write(problems, read(problems).replace(problem, fixed) + "- step reviewed S01 2026-01-01\n")
        save("Step reviewed: M001-P001 S01")
        status("step review round 2 started", "record the checks for N01 in round 2")
        write(problems, read(problems).replace("fixed abc1234 | |", "fixed abc1234 | confirmed |"))
        write(progress, read(progress).replace("in progress", "complete"))
        status("uncommitted step S01: complete", "uncommitted step transition")
        save("Step closed: M001-P001 S01")
        write(problems, read(problems) + "- plan reviewed 2026-01-01\n")
        save("Plan reviewed: M001-P001")
        status("no open step, run plan-close", "plan review round 1 started", "continue review-plan", "failed test names",
               "without opening another round", "python -m tools.test\n", 'python -m tools.test "COMMAND docs_lint passes"')
        for number in (2, 3):
            previous = fixed.replace("N01 | S01 | 1", f"N0{number} | plan | {number - 1}")
            write(problems, read(problems).replace("\n## Records", previous + "\n## Records") + "- plan reviewed 2026-01-01\n")
            save("Plan reviewed: M001-P001")
            status(f"plan review round {number} started", f"record the checks for N0{number} in round {number}")
            write(problems, read(problems).replace("fixed abc1234 | |", "fixed abc1234 | confirmed |"))
        write(problems, read(problems) + f"- review passed {command('git', 'rev-parse', '--short=12', 'HEAD')} 2026-01-01\n")
        save("Review passed: M001-P001")
        status("plan review pass recorded")
        command("git", "-c", "user.name=t", "-c", "user.email=t@t", "merge", "--squash", "plan/M001-P001", cwd=root)
        if "uncommitted changes in the main repository" not in command(sys.executable, "-B", "-m", "tools.progress", "status", cwd=root):
            errors.append("missing warning for a staged squash without PLAN_MERGE")
        write(root / ".git/PLAN_MERGE", "M001-P001\n")
        if "interrupted plan merge" not in command(sys.executable, "-B", "-m", "tools.progress", "status", cwd=root):
            errors.append("missing interrupted plan merge")
    return errors, 16
