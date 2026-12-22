import json
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from tools import _lib, architecture, measurements, milestone_create, plan_create
from tools._lib import PROGRESS_HEADER, ROOT, fail, read, table_lines, write, write_bytes
from tools.recovery_test import BINDINGS


def selftest():
    cases = {}
    folder = _lib.MILESTONES / "tmp"
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        root = Path(temp) / "main"
        tree = Path(temp) / "M001-P001"

        def command(*args, cwd=root, provider="", expected=0):
            env = dict(os.environ, SETUP_PROVIDER=provider)
            result = subprocess.run(args, cwd=cwd, env=env, capture_output=True)
            if result.returncode != expected or b"Traceback" in result.stderr:
                fail(f"measurement sample {args}: {result.stderr.decode('utf-8', errors='replace')}")
            return result.stdout

        def tool(name, *args, **options):
            return command(sys.executable, "-B", "-m", "tools." + name, *args, cwd=tree, **options)

        for pattern in ("tools/*.py", "tools/providers/*.py", "docs/rulesets/*.md", "AGENTS.md", ".gitignore"):
            for path in ROOT.glob(pattern):
                write_bytes(root / path.relative_to(ROOT), path.read_bytes())
        write(root / "tools/project.toml", BINDINGS)
        write(root / architecture.NAME, architecture.TEMPLATE)
        write(root / "docs/MEMORY.md", "")
        milestone = milestone_create.TEMPLATE.format(id="M001", name="route", date="2026-01-01", title="Route")
        feature = "| F01 | Route | new | TEST route passes | M001-P001 | in progress |\n"
        write(root / "docs/milestones/M001-route.md", milestone.replace("draft", "open").replace("\n## Bugs", feature + "\n## Bugs"))
        plan = Path("docs/plans/M001-P001-route")
        text = plan_create.TEMPLATE.format(id="M001-P001", title="Route", milestone="M001", type="feature", field="features")
        step = "| S01 | F01 | Private task | TEST route passes | none | deep | I01 |\n"
        write(root / plan / "plan.md", text.replace("draft", "in progress").replace("features: []", "features: [F01]").replace("\n## Fix", step + "\n## Fix"))
        plan_create.skeleton(root / plan)
        write(root / plan / plan_create.IMPLEMENTATION, plan_create.implementation_text(plan_create.SAMPLE_ROWS))
        row = dict(zip(PROGRESS_HEADER, ("S01", "F01", "open", "", "")))
        write(root / plan / "progress.md", "\n".join(table_lines(PROGRESS_HEADER, [row])) + "\n")
        command("git", "init", "-qb", "milestone/M001-route")
        for key, value in (("user.name", "t"), ("user.email", "t@t"), ("commit.gpgsign", "false"), ("core.hooksPath", ".no-hooks")):
            command("git", "config", key, value)
        command("git", "add", ".")
        command("git", "commit", "-qm", "Plan created: M001-P001")
        command("git", "worktree", "add", "-qb", "plan/M001-P001", tree)
        with patch.object(_lib, "_MAIN_ROOT", [root / ".git"]):
            logs = _lib.milestone_logs() / "measurements"
            prepare = ("context", "prepare", "--role", "main")
            tool(*prepare, "--goal", "Private goal")
            tool(*prepare, "--step", "S01", expected=1)
            cases["read only"] = not list(measurements.events()) and not logs.exists()
            tool("step_close", "start", "S01")
            tool("step_close", "start", "S01", provider="codex")
            index = json.loads(tool(*prepare, "--step", "S01", provider="codex"))
            tool("step_close", "close", "S01", expected=1)
            tool("step_close", "revert", "S01", provider="claude")
            tool("step_close", "revert", "S01", expected=1)
            tool("step_close", "start", "S01")
            full = json.loads(tool(*prepare, "--step", "S01", "--trigger", "full"))
            progress = tree / plan / "progress.md"
            write(progress, read(progress).replace("in progress", "complete"))
            tool("step_close", "close", "S01")
            tool("step_close", "close", "S01")
            rows = list(measurements.events())
            cases["resume"] = [row["type"] for row in rows] == ["start", "context", "revert", "context", "close"]
            cases["timing"] = bool(rows) and rows[0]["at"] < rows[-1]["at"]
            cases["scope"] = [{k: row[k] for k in ("selected", "full")} for row in rows if row["type"] == "context"] == [
                index["rule_bytes"], full["rule_bytes"],
            ]
            cases["clean"] = not command("git", "status", "--porcelain") and not command("git", "status", "--porcelain", cwd=tree)
            cases["private"] = all(row["plan"] == "M001-P001" and row["step"] == "S01" and
                                   row.keys() <= {"type", "at", "plan", "step", "selected", "full"}
                                   for row in (json.loads(read(path)) for path in logs.glob("*.json")))
            event = {"type": "start", "at": 1, "plan": "M001-P001", "step": "S01"}
            for i, bad in enumerate((dict(event, at=float("inf")), dict(event, step="plan"), dict(event, command="private"),
                                     dict(event, type="context", selected=True, full=4), dict(event, type="context", selected=5, full=4))):
                write(logs / f"{i}.json", json.dumps(bad))
            write_bytes(logs / "broken.json", b"\xff")
            cases["invalid"] = list(measurements.events()) == rows
            old = {"at": 2, "plan": "M001-P001", "step": "S09"}
            write(logs / "old.json", json.dumps({measurements.LEGACY_TYPE: "close", **old}))
            cases["old key"] = [row for row in measurements.events() if row["step"] == "S09"] == [{"type": "close", **old}]
            (logs / "old.json").unlink()
            with ThreadPoolExecutor(max_workers=4) as pool:
                list(pool.map(lambda i: measurements.record("context", f"M001-P{i:03}", "S02-fix", selected=1, full=2), range(2, 10)))
            cases["parallel"] = {row["plan"] for row in measurements.events() if row["step"] == "S02-fix"} == {
                f"M001-P{i:03}" for i in range(2, 10)
            }
            write(root / ".gitignore", "")
            before = list(measurements.events())
            measurements.record("start", "M001-P010", "S01")
            cases["unignored"] = list(measurements.events()) == before
    if failures := [name for name, result in cases.items() if not result]:
        fail("measurements selftest failed: " + ", ".join(failures))
    print(f"measurements selftest passed: {len(cases)} checks")
