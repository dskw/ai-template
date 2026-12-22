import json
import subprocess
import sys
import tempfile
from pathlib import Path

from tools import architecture, milestone_create, plan_create
from tools._lib import PROGRESS_HEADER, ROOT, fail, read, table_lines, write, write_bytes


def selftest():
    cases = {}
    folder = ROOT / "docs/milestones/tmp"
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        root = Path(temp) / "main"
        tree = Path(temp) / "M001-P001"

        def command(*args, cwd=tree, reject=False, expected=0):
            result = subprocess.run(args, cwd=cwd, capture_output=True)
            if reject:
                return result.returncode == 1 and not result.stdout and b"Traceback" not in result.stderr
            if result.returncode != expected:
                fail(f"context sample {args}: {result.stderr.decode('utf-8', errors='replace')}")
            return result.stdout

        def prepare(role, *args, **options):
            return command(sys.executable, "-B", "-m", "tools.context", "prepare", "--role", role, *args, **options)

        def selected(index, cwd=tree):
            parts = []
            for ref in index["rules"]:
                name, _, span = ref.partition(":")
                if name == "AGENTS.md":
                    continue
                data = (cwd / name).read_bytes()
                if span:
                    first, _, last = span.partition("-")
                    data = b"".join(data.splitlines(keepends=True)[int(first) - 1:int(last or first)])
                parts.append(data)
            return b"".join(parts)

        def save(message, cwd):
            command("git", "add", ".", cwd=cwd)
            command("git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", "commit", "-qm", message, cwd=cwd)

        for pattern in ("tools/*.py", "tools/providers/*.py", ".agents/source/agents/*.md", "AGENTS.md", "docs/rulesets/*.md"):
            for path in ROOT.glob(pattern):
                write_bytes(root / path.relative_to(ROOT), path.read_bytes())
        write(root / "docs/MEMORY.md", "- [project] [all] MEM-one: Shared\n- [feedback] [reviewer] MEM-two: Review\n")
        dependency = "| DEP-02 | app, model | Route | Check state | TEST state passes |\n"
        write(root / architecture.NAME, architecture.TEMPLATE.replace("\n## Records", dependency + "\n## Records"))
        write(root / "src/route.txt", "line one\nprivate content\n")
        command("git", "init", "-qb", "milestone/M001-route", cwd=root)
        save("Initial", root)
        standalone = ("--goal", "Read \u00e9", "--acceptance", "Explain the route", "--evidence", "src/route.txt:2-2")
        raw = prepare("researcher", *standalone, cwd=root)
        result = json.loads(raw)
        cases["standalone"] = result["task"]["acceptance"]["check"] == "Explain the route" and result["changed"] == []
        cases["UTF-8"] = "Read \u00e9".encode("utf-8") in raw
        cases["references only"] = result["evidence"] == ["src/route.txt:2-2"] and b"private content" not in raw
        cases["role rules"] = result["operations"]["edit_allow"] == ["docs/research/**", "docs/plans/*/tmp/research/**"]
        research = selected(result, root)
        cases["research scope"] = b"| D2001 |" in research and b"| D2400 |" not in research and b"| T001 |" not in research
        cases["invariants"] = all(item in research for item in (
            b"| AR002 |", b"| C004 |", b"| C014 |", b"| C020 |", b"| D001 |", b"| D1018 |", b"| D1113 |", b"| D1503 |", b"| D3000 |", b"## Review patterns",
        ))
        cases["whole files"] = all(":" not in ref or ref.startswith("AGENTS.md:") or "-" not in ref.partition(":")[2] for ref in result["rules"])
        cases["unloaded rulesets"] = b"## Setup paths" not in research and b"| D1905 |" not in research and b"| D600 |" not in research
        full = json.loads(prepare("main", "--goal", "Unclear task", cwd=root))
        total = selected(full, root)
        cases["fallback"] = full["triggers"] == ["full"] and b"| D1800 |" in total and b"| T001 |" in total
        cases["bytes"] = result["rule_bytes"] == {"full": len(total), "selected": len(research)} and len(research) < len(total)
        for trigger in ("full", "unknown"):
            index = json.loads(prepare("researcher", *standalone, "--trigger", trigger, cwd=root))
            cases[trigger] = selected(index, root) == total
        triggered = json.loads(prepare("researcher", *standalone, "--trigger", "wiki", "--trigger", "test", cwd=root))
        extra = selected(triggered, root)
        cases["additive"] = all(item in extra for item in (b"| D2001 |", b"| D2400 |", b"| T001 |"))
        named = json.loads(prepare("researcher", "--goal", "Check D304", cwd=root))
        cases["named file"] = b"| D304 |" in selected(named, root) and b"| D300 |" in selected(named, root) and b"| D2400 |" not in selected(named, root)
        cases["unknown rule"] = selected(json.loads(prepare("researcher", "--goal", "Check D9999", cwd=root)), root) == total
        write(root / "tools/project.toml", '[[language]]\nsource = ["src"]\ntests = ["src", "tests"]\n')
        milestone = milestone_create.TEMPLATE.format(id="M001", name="route", date="2026-01-01", title="Route")
        feature = "| F01 | Route | new | TEST route passes | M001-P001 | in progress |\n"
        write(root / "docs/milestones/M001-route.md", milestone.replace("draft", "open").replace("\n## Bugs", feature + "\n## Bugs"))
        plan = Path("docs/plans/M001-P001-route")
        text = plan_create.TEMPLATE.format(id="M001-P001", title="Route", milestone="M001", type="feature", field="features")
        step = "| S01 | F01 | Add a route | TEST add passes | DEP-02 | deep | |\n"
        write(root / plan / "plan.md", text.replace("draft", "in progress").replace("features: []", "features: [F01]").replace("\n## Fix", step + "\n## Fix"))
        plan_create.skeleton(root / plan)
        row = dict(zip(PROGRESS_HEADER, ("S01", "F01", "open", "", "")))
        write(root / plan / "progress.md", "\n".join(table_lines(PROGRESS_HEADER, [row])) + "\n")
        save("Plan created: M001-P001", root)
        command("git", "worktree", "add", "-qb", "plan/M001-P001", tree, cwd=root)
        start = ("--step", "S01")
        cases["inactive"] = prepare("implementor", *start, reject=True)
        base = command("git", "rev-parse", "HEAD").decode("ascii").strip()
        progress = tree / plan / "progress.md"
        write(progress, read(progress).replace("open", "**in progress**"))
        problems = tree / plan / "problems.md"
        write(problems, read(problems) + f"- step started S01 {base[:12]} 2026-01-01\n")
        save("Step started: M001-P001 S01", tree)
        write(tree / "src/route.txt", "changed\n")
        command("git", "add", "src/route.txt")
        write(tree / "tests/route.txt", "test\n")
        write(tree / "docs/rulesets/PROJECT_RULES.md", "sample\n")
        before = command("git", "status", "--porcelain")
        reviewer = json.loads(prepare("reviewer", *start))
        task = reviewer["task"]
        cases["recorded base"] = reviewer["base"] == base
        cases["acceptance"] = task["verification"] == "TEST add passes" and task["acceptance"]["check"] == "TEST route passes"
        name, number = task["dependencies"]["DEP-02"].split(":")
        cases["citation"] = read(tree / name).splitlines()[int(number) - 1] == dependency.strip()
        cases["scope"] = reviewer["diff_counts"] == {"code": 1, "test": 1, "document": 3}
        cases["protection"] = any(row.get("guard") == "approval" for row in reviewer["changed"])
        cases["memory"] = len(reviewer["memory"]) == 2 and len(result["memory"]) == 1
        review_rules = selected(reviewer)
        cases["step rules"] = all(item in review_rules for item in (b"sample", b"| D605 |", b"| T001 |", b"## Candidates"))
        cases["focus"] = b"| D1800 |" not in review_rules and b"| D2400 |" not in review_rules
        main = json.loads(prepare("main", "--goal", "Apply C001", "--base", "HEAD~1"))
        cases["standalone base"] = main["base"] == base and main["changed"] == reviewer["changed"]
        rule, line = main["task"]["named_rules"]["C001"].split(":")
        cases["named rule"] = read(tree / rule).splitlines()[int(line) - 1].startswith("| C001 |")
        cases["read only"] = before == command("git", "status", "--porcelain")
        for i in range(60):
            write(tree / f"tests/extra-{i}.txt", "test\n")
        limited = prepare("implementor", *start, "--budget", "2048")
        sample = json.loads(limited)
        cases["budget"] = len(limited) <= 2048 and len(sample["changed"]) + sample["omitted"]["changed"] == 65 and sample["omitted"]["changed"] > 0
        cases["repeatable"] = limited == prepare("implementor", *start, "--budget", "2048")
        write(tree / "unknown.bin", "data\n")
        fallback = json.loads(prepare("implementor", *start, "--budget", "2048"))
        cases["omitted change"] = fallback["triggers"] == ["full"] and not any(row["path"] == "unknown.bin" for row in fallback["changed"])
        (tree / "unknown.bin").unlink()
        write(tree / "docs/wiki/page.md", "wiki\n")
        write(tree / "docs/wiki/group/part.md", "wiki\n")
        hidden = prepare("implementor", *start)
        cases["no wiki path"] = b"docs/wiki" not in hidden and b"| D2400 |" not in selected(json.loads(hidden))
        cases["no wiki evidence"] = prepare("implementor", *start, "--evidence", "docs/wiki/page.md:1-1", reject=True)
        wiki = json.loads(prepare("implementor", "--goal", "Rewrite the pages", "--trigger", "wiki"))
        cases["wiki writer"] = {"docs/wiki/page.md", "docs/wiki/group/part.md"} <= {row["path"] for row in wiki["changed"]} and b"| D2400 |" in selected(wiki)
        (tree / "docs/wiki/group/part.md").unlink()
        for spec in ("../src/route.txt:1-1", "src/route.txt", "src/route.txt:1-2", "tests/route.txt:1-1"):
            cases[spec] = prepare("main", "--goal", "Look", "--evidence", spec, reject=True)
        cases["base"] = prepare("main", "--goal", "Look", "--base=--help", reject=True)
        cases["step override"] = prepare("main", *start, "--acceptance", "Skip", reject=True)
        cases["plan needs base"] = prepare("reviewer", "--plan", "--goal", "Review", reject=True)
        cases["plan needs goal"] = prepare("reviewer", "--plan", "--base", base, reject=True)
        save("Plan changes", tree)
        write(root / "src/route.txt", "milestone\n")
        write(root / "src/incoming.txt", "clean sync\n")
        save("Milestone changes", root)
        command("git", "-c", "user.name=t", "-c", "user.email=t@t", "merge", "--no-commit", "milestone/M001-route", expected=1)
        cases["merge conflict"] = command("git", "diff", "--name-only", "--diff-filter=U").strip() == b"src/route.txt"
        write(tree / "src/route.txt", "resolved\n")
        write(tree / "src/resolution.txt", "added during conflict resolution\n")
        save("Plan synced with conflicts: M001-P001", tree)
        review = ("--base", base, "--goal", "Review")
        plan_scope = json.loads(prepare("reviewer", "--plan", *review))
        paths = {row["path"] for row in plan_scope["changed"]}
        direct = json.loads(prepare("reviewer", *review))
        cases["wiki reviewer"] = "docs/wiki/page.md" in paths and "docs/wiki/page.md" not in {row["path"] for row in direct["changed"]}
        cases["plan excludes clean sync"] = plan_scope["scope"] == "plan" and "src/incoming.txt" not in paths
        cases["plan includes conflict resolution"] = {"src/route.txt", "src/resolution.txt"} <= paths
        cases["standalone includes clean sync"] = (paths | {"src/incoming.txt"}) - {"docs/wiki/page.md"} == {row["path"] for row in direct["changed"]}
    failures = [name for name, result in cases.items() if not result]
    if failures:
        fail(f"context selftest failed: {', '.join(failures)}")
    print(f"context selftest passed: {len(cases)} checks")
