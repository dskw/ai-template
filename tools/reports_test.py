import datetime
import json
import re
import sys
import tempfile
from pathlib import Path

from tools import licenses, milestone_create, plan_create, reports
from tools._lib import PROGRESS_HEADER, ROOT, fail, read, run, table_lines, write, write_bytes


def selftest():
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        milestones = root / "docs/milestones"
        reviews = root / "docs/reviews"
        data = reviews / "milestone-performance-report"
        page = data.with_suffix(".html")
        log = milestones / "tmp/logs/agent-runs.jsonl"

        def command(*args, refused=""):
            code, output = run(args, cwd=root)
            if (refused and (not code or refused not in output)) or (not refused and code):
                fail(f"reports selftest: {args} expected {refused or 'success'}, got {output}")
            return output.strip()

        def tool(name, *args, refused=""):
            return command(sys.executable, "-B", "-m", "tools." + name, *args, refused=refused)

        def commit(title):
            command("git", "add", ".")
            command("git", "commit", "-qm", title)

        for pattern in ("tools/*.py", "tools/providers/*.py", "tools/report.html", ".agents/source/agents/*.md"):
            for path in ROOT.glob(pattern):
                write_bytes(root / path.relative_to(ROOT), path.read_bytes())
        write(root / ".gitignore", "docs/milestones/tmp/\n__pycache__/\n")
        changelog = root / "CHANGELOG.md"
        previous = "# v1.2.3 - 2020-04-02 12:00:00\n- New feature: Map\n"
        write(changelog, previous)
        write(root / "tools/project.toml", 'main_branch = "main"\n[security]\nmanifests = ["deps.lock"]\n[licenses]\ncommercial = false\npaid = false\nfree = []\nheld = []\n')
        write(root / "docs/LICENSES.md", "\n".join(table_lines(licenses.LICENSES_HEADER, [])) + "\n")
        command("git", "init", "-qb", "main")
        for key, value in (("user.name", "Report"), ("user.email", "test@example.invalid"), ("commit.gpgsign", "false"), ("core.hooksPath", ".no-hooks"), ("core.excludesFile", ".gitignore")):
            command("git", "config", key, value)
        for key, date in (("M004", "2020-03-01"), ("M003", "2020-04-02")):
            text = milestone_create.TEMPLATE.format(id=key, name="map", date="2020-01-01", title="Map </script><script>attack()")
            if key == "M003":
                text = text.replace("\n\n## Bugs", "\n| F01 | Scale | new | TEST scale passes | M003-P001 | **done** |\n\n## Bugs")
                prior = plan_create.TEMPLATE.format(id="M003-P001", title="Scale", milestone=key, type="feature", field="features")
                write(root / "docs/plans/archive/M003-P001-scale/plan.md",
                      prior.replace("[]", "[F01]").replace("draft", "closed").replace("closed:\n", "closed: 2020-04-02\n"))
            write(milestones / f"archive/{key}-map.md", text.replace("draft", "closed").replace("closed:\n", f"closed: {date}\n"))
        legacy = data / "M004.json"
        original_bytes = json.dumps({
            "schema": 1, "id": "M004", "closed": "2020-03-01", "title": "Original map", "features": 0, "plans": 0,
            "steps": 0, "step_reviews": 0, "step_with_findings": 0, "plan_reviews": 0, "plan_with_findings": 0,
            "important_fixed": 0, "bugs_fixed": None, "usage": None,
        }).encode("ascii")
        write_bytes(legacy, original_bytes)
        commit("Initial project")
        command("git", "checkout", "-qb", "milestone/M001-map")
        for key, state in (("M001", "open"), ("M002", "draft")):
            text = milestone_create.TEMPLATE.format(id=key, name="map", date="2021-01-01", title="Map")
            text = text.replace("draft", state).replace("## Goal\n", "## Goal\nShow a map.\n")
            write(milestones / f"{key}-map.md", text.replace("\n\n## Bugs", "\n| F01 | Show a map | new | TEST map passes | | open |\n\n## Bugs"))
        plan = root / "docs/plans/archive/M001-P001-map"
        text = plan_create.TEMPLATE.format(id="M001-P001", title="Map", milestone="M001", type="refactor", field="features")
        write(plan / "plan.md", text.replace("draft", "closed").replace("closed:\n", "closed: 2021-02-01\n"))
        plan_create.skeleton(plan)
        row = dict(zip(PROGRESS_HEADER, ("S01", "F01", "complete", "evidence/S01.txt", "1")))
        write(plan / "progress.md", "\n".join(table_lines(PROGRESS_HEADER, [row])) + "\n")
        write(plan / "evidence/S01.txt", "Passed\n")
        write(plan / "problems.md", read(plan / "problems.md") + "- step started S01 abc1234 2021-01-02\n")
        write(root / "deps.lock", "map 1.0\n")
        command("git", "add", ".")
        tool("progress")
        commit("Milestone created: M001")
        tool("milestone_close", "migrate", "M002", refused="no passed security review")
        if "status: open" not in read(milestones / "M001-map.md"):
            fail("a premature close without a security review closed the milestone")
        tool("milestone_close", "security-reviewed")
        write(log, '{"agent":"implementor","plan":"M001-P001","step":"S01","tokens":91,"seconds":12}\n')
        for number, action in enumerate(("start", "context", "close")):
            event = {"type": action, "plan": "M001-P001", "step": "S01", "at": number}
            if action == "context":
                event.update(selected=5, full=9)
            write(log.parent / "measurements" / f"{number}.json", json.dumps(event))
        note = reviews / "notes.txt"
        write(note, "Keep <script> & text\n")
        tool("milestone_close", "migrate", "M002", refused="commit other changes")
        if not log.exists() or page.exists():
            fail("a failed close changed the report or lost the log")
        commit("Save notes")
        command("git", "config", "user.name", "")
        tool("milestone_close", "migrate", "M002", refused="milestone is open again")
        command("git", "config", "user.name", "Report")
        if log.exists() or "status: open" not in read(milestones / "M001-map.md"):
            fail("expected a retry after log cleanup")
        tool("milestone_close", "migrate", "M002")
        first = data / "M001.json"
        if log.exists() or json.loads(read(first))["usage"]["tokens"] != 91 or "</script><script>attack()" in read(page):
            fail("early close lost usage data or inserted active HTML")
        delivery = json.loads(read(first))["delivery"]
        if delivery["step_seconds"] != 2 or delivery["selected_bytes"] != 5 or delivery["agents"][0]["tokens"] != 91:
            fail("close retry lost measurements")
        if legacy.read_bytes() != original_bytes or '"reconstructed": true' not in read(page):
            fail("expected reconstructed metrics without a change to the original snapshot")
        frozen = root / tool("reports", "one-off", "Map & route")
        if not re.fullmatch(r"[0-9]{8}-[0-9]{4}-Map-route.html", frozen.name) or "Map &amp; route" not in read(frozen):
            fail("expected a timestamp and an escaped title")
        before = frozen.read_bytes(), first.read_bytes()
        commit("Save frozen report")
        current = milestones / "M002-map.md"
        write(current, read(current).replace("| open |", "| dropped |"))
        tool("progress")
        commit("Feature dropped: M002 F01")
        clean = read(current)
        bug = "| B01 | Scale error | M003-F01 | user | TEST scale passes | | none |\n"
        write(current, clean.replace("\n## Out of scope", bug + "\n## Out of scope"))
        commit("Bug reported: M002 B01")
        write(current, clean)
        command("git", "commit", "-qam", "Bug fixed: M002 B01", "-m", "Correct map scale")
        tool("milestone_close", "reviewed")
        previous_page = page.read_bytes()
        write(first, json.dumps({**json.loads(before[1]), "usage": None}))
        tool("reports", "milestone", refused="restore changed or deleted")
        first.unlink()
        tool("reports", "milestone", refused="restore changed or deleted")
        original = first.relative_to(root).as_posix()
        command("git", "add", "--", original)
        tool("milestone_close", refused="restore changed or deleted")
        if first.exists() or page.read_bytes() != previous_page:
            fail("a missing snapshot changed the report")
        command("git", "restore", "--source=HEAD", "--staged", "--worktree", "--", original)
        command("git", "config", "user.name", "")
        tool("milestone_close", refused="Version: 1.2.4")
        command("git", "config", "user.name", "Report")
        if read(changelog) != previous or command("git", "status", "--porcelain", "--", "CHANGELOG.md"):
            fail("a refused release changed the changelog")
        tool("milestone_close")
        if json.loads(read(data / "M002.json"))["delivery"]["later_defects"] != 1 or legacy.read_bytes() != original_bytes:
            fail("the close lost a linked defect or changed an original snapshot")
        if read(changelog).count("# v1.2.4 ") != 1 or not read(changelog).endswith(previous):
            fail("the close retry did not preserve the previous release")
        index = data / "index.json"
        if json.loads(read(index))["milestones"] != ["M004.json", "M003.json", "M001.json", "M002.json"]:
            fail("expected the closed milestones once each in date and id order")
        for path in (page, index, first, data / "M002.json"):
            command("git", "cat-file", "-e", "HEAD:" + path.relative_to(root).as_posix())
        if before != (frozen.read_bytes(), first.read_bytes()):
            fail("the close changed a frozen report or an archived snapshot")
        for legend in ("<h2>Legend</h2>", "Colours and missing data", "Later defects"):
            if legend not in read(page):
                fail(f"the report page lacks the legend text: {legend}")
        page.unlink()
        index.unlink()
        tool("reports", "milestone")
        if command("git", "status", "--porcelain"):
            fail("the rebuild after log removal changed the report")
        text_page = root / tool("reports", "one-off", "Notes", "--text", "docs/reviews/notes.txt")
        if "Keep &lt;script&gt; &amp; text" not in read(text_page) or text_page.with_suffix("").exists():
            fail("expected one standalone page of plain text")
        for minutes in (0, 1):
            stamp = datetime.datetime.now() + datetime.timedelta(minutes=minutes)
            write(reviews / f"{stamp:%Y%m%d-%H%M}-Collision.html", "Keep this\n")
        tool("reports", "one-off", "Collision", refused="already exists")
        if any(read(path) != "Keep this\n" for path in reviews.glob("*-Collision.html")):
            fail("one-off overwrote a file")
        tool("reports", "one-off", "../escape", refused="without a path")
        tool("reports", "one-off", "Escape", "--text", "../outside", refused="unsafe report path")
        command("git", "rm", "--cached", "--", original)
        command("git", "commit", "-qm", "Test a project before the first snapshot")
        for change in ({"steps": None}, {"plans": "1"}, {"usage": {"runs": "bad"}}, {"delivery": None},
                       {"delivery": dict(delivery, step_seconds=float("inf"))}, {"delivery": dict(delivery, timed_steps=True)},
                       {"delivery": dict(delivery, selected_bytes=10, full_bytes=9)},
                       {"delivery": dict(delivery, agents=[dict(delivery["agents"][0], provider="private")])},
                       {"delivery": dict(delivery, rounds=[{"scope": "plan", "round": 1, "important": -1, "nit": 0}])}):
            bad = json.dumps({**json.loads(before[1]), **change})
            write(first, bad)
            tool("reports", "milestone", refused="expected the snapshot")
            if read(first) != bad:
                fail("rebuild overwrote a broken snapshot")
        split = dict(delivery["agents"][0], tier="deep", asked_model="large", observed_model="other", usage_gap="no usage record")
        for agents, wanted in (([delivery["agents"][0]], True), ([split], True), ([dict(split, tier="huge")], False),
                               ([dict(split, asked_model="a b")], False), ([dict(split, usage_gap="private")], False), ([split, split], False)):
            if reports.valid_delivery({**json.loads(before[1]), "delivery": dict(delivery, agents=agents)}) != wanted:
                fail(f"an agent group of a snapshot: expected {wanted} for {agents}")
        first.unlink()
        try:
            first.symlink_to(note)
        except OSError:
            pass
        else:
            tool("reports", "milestone", refused="unsafe report path")
    print("reports selftest passed")
