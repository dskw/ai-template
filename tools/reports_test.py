import datetime
import json
import re
import sys
import tempfile
from pathlib import Path

from tools import licenses, milestone_create, plan_create
from tools._lib import ROOT, fail, read, run, table_lines, write, write_bytes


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

        for pattern in ("tools/*.py", "tools/providers/*.py", "tools/report.html"):
            for path in ROOT.glob(pattern):
                write_bytes(root / path.relative_to(ROOT), path.read_bytes())
        write(root / ".gitignore", "docs/milestones/tmp/\n__pycache__/\n")
        changelog = root / "CHANGELOG.md"
        previous = "# v1.2.3 - 2020-04-02 12:00:00\n- New feature: Map\n"
        write(changelog, previous)
        write(root / "tools/project.toml", 'main_branch = "main"\n[licenses]\ncommercial = false\npaid = false\nfree = []\nheld = []\n')
        write(root / "docs/LICENSES.md", "\n".join(table_lines(licenses.LICENSES_HEADER, [])) + "\n")
        command("git", "init", "-qb", "main")
        for key, value in (("user.name", "Report"), ("user.email", "test@example.invalid"), ("commit.gpgsign", "false"), ("core.hooksPath", ".no-hooks"), ("core.excludesFile", ".gitignore")):
            command("git", "config", key, value)
        for key, date in (("M004", "2020-03-01"), ("M003", "2020-04-02")):
            text = milestone_create.TEMPLATE.format(id=key, name="map", date="2020-01-01", title="Map </script><script>attack()")
            write(milestones / f"archive/{key}-map.md", text.replace("draft", "closed").replace("closed:\n", f"closed: {date}\n"))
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
        command("git", "add", ".")
        tool("progress")
        commit("Milestone created: M001")
        write(log, '{"agent":"implementor","plan":"M001-P001","step":"S01","tokens":91,"seconds":12}\n')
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
        frozen = root / tool("reports", "one-off", "Map & route")
        if not re.fullmatch(r"[0-9]{8}-[0-9]{4}-Map-route.html", frozen.name) or "Map &amp; route" not in read(frozen):
            fail("expected a timestamp and an escaped title")
        before = frozen.read_bytes(), first.read_bytes()
        commit("Save frozen report")
        current = milestones / "M002-map.md"
        write(current, read(current).replace("| open |", "| dropped |"))
        tool("progress")
        commit("Feature dropped: M002 F01")
        command("git", "commit", "--allow-empty", "-qm", "Bug fixed: M002 B01", "-m", "Correct map scale")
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
        if read(changelog).count("# v1.2.4 ") != 1 or not read(changelog).endswith(previous):
            fail("the close retry did not preserve the previous release")
        index = data / "index.json"
        if json.loads(read(index))["milestones"] != ["M004.json", "M003.json", "M001.json", "M002.json"]:
            fail("expected the closed milestones once each in date and id order")
        for path in (page, index, first, data / "M002.json"):
            command("git", "cat-file", "-e", "HEAD:" + path.relative_to(root).as_posix())
        if before != (frozen.read_bytes(), first.read_bytes()):
            fail("the close changed a frozen report or an archived snapshot")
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
        for change in ({"steps": None}, {"plans": "1"}, {"usage": {"runs": "bad"}}):
            bad = json.dumps({**json.loads(before[1]), **change})
            write(first, bad)
            tool("reports", "milestone", refused="expected the snapshot")
            if read(first) != bad:
                fail("rebuild overwrote a broken snapshot")
        first.unlink()
        try:
            first.symlink_to(note)
        except OSError:
            pass
        else:
            tool("reports", "milestone", refused="unsafe report path")
    print("reports selftest passed")
