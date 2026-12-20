import os
import subprocess
import sys
import tempfile
from pathlib import Path

from tools._lib import ROOT, fail, write, write_bytes


def selftest():
    folder = ROOT / "docs/research/tmp"
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        root = Path(temp)

        def command(*args, expected=0):
            env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
            result = subprocess.run(args, cwd=root, env=env, capture_output=True)
            if result.returncode != expected:
                fail(f"growth selftest: {args}: {result.stderr.decode(errors='replace')}")
            return (result.stderr if expected else result.stdout).decode("utf-8").replace("\r\n", "\n").strip()

        def git(*args):
            return command("git", *args)

        def sizes(*args, **options):
            return command(sys.executable, "-m", "tools.check", "sizes", *args, **options)

        def check(*expected):
            body = git("log", "-1", "--format=%B")
            report = sizes("--since", "HEAD^", "--ref", "HEAD")
            if body.count("Template growth") != 1 or report not in body or any(line not in body for line in expected):
                fail(f"growth selftest: expected {expected} and {report!r} in {body!r}")

        for pattern in ("tools/*.py", "tools/providers/*.py"):
            for path in ROOT.glob(pattern):
                write_bytes(root / path.relative_to(ROOT), path.read_bytes())
        git("init", "-qb", "main")
        for key, value in (("user.name", "t"), ("user.email", "t@t"), ("commit.gpgsign", "false"), ("core.autocrlf", "false")):
            git("config", key, value)
        write(root / ".gitignore", "__pycache__/\n")
        header = "| ID | Rule |\n|---|---|\n"
        a, b = root / "docs/A_CONVENTIONS.md", root / "docs/B_CONVENTIONS.md"
        link = "Rule X8 is in `tools/PROVIDER.md`. Rule X9 is in `docs/design/OTHER.md`.\n"
        write(a, link + header + "| X1 | Old |\n| X3 | Move |\n| X10 | Ten |\n")
        write(b, header + "| X2 | Two |\n| X4 | Same |\n")
        write(root / "tools/PROVIDER.md", header + "| X8 | ABC |\n")
        git("add", ".")
        git("commit", "-qm", "Start")
        git("checkout", "-qb", "setup/sample")
        setup = (sys.executable, "-m", "tools.setup", "hooks")
        hooks = root / ".git/hooks"
        message_hook = hooks / "commit-msg"
        for custom in (b"#!/bin/sh\nfalse\n", b"#!/usr/bin/env python\nraise SystemExit(1)\n"):
            write_bytes(message_hook, custom)
            if "commit-msg" not in command(*setup, expected=1) or message_hook.read_bytes() != custom or (hooks / "pre-commit").exists():
                fail("growth selftest: changed existing hooks")
        message_hook.unlink()
        command(*setup)
        command(*setup)
        (hooks / "pre-commit").unlink()
        git("config", "core.hooksPath", ".git/hooks")
        command("git", "-c", "core.editor=:", "commit", "--allow-empty", expected=1)
        for bad in ("#12 No provenance", "#12 Bad\n\nApplied by: claude, claude-sonnet-5-5", "#12 Bad\n\nApplied by: human\nReviewed by: nobody"):
            result = subprocess.run(["git", "commit", "--allow-empty", "-qm", bad], cwd=root, capture_output=True)
            if result.returncode != 1 or b"Applied by: <provider>, <model>, effort <effort>" not in result.stderr and b"Reviewed by:" not in result.stderr:
                fail(f"growth selftest: accepted {bad!r}")
        git("commit", "--allow-empty", "-qm", "#12 Keep the subject\n\nApplied by: claude, claude-sonnet-5-5, effort medium")
        check("#12 Keep the subject")
        write(a, link + header + "| X10 | New |\n| X5 | Add |\n")
        write(b, (header + "| X4 |Same|\n| X3 | Move |\n| X2 | New |\n").replace("\n", "\r\n"))
        write(root / "tools/PROVIDER.md", header + "| X8 | DEF |\n")
        for name in ("docs/design/OTHER.md", "docs/rulesets/PROJECT_RULES.md", "docs/wiki/page.md", ".claude/skills/a/SKILL.md",
                     ".agents/agents/a.md", "docs/research/trial.md", "docs/plans/plan.md", "docs/memories/MEM.md"):
            write(root / name, header + "| X9 | Ignore |\n")
        skill, agent = ".agents/skills/a/SKILL.md", ".agents/source/agents/a.md"
        write(root / skill, "A" * 900000)
        write(root / agent, "Agent")
        git("add", ".")
        write(a, header + "| X100 | Unstaged |\n")
        message = "Add rules\n\nExplanation. Refs #12\n\nReviewed-by: Tester\nReviewed by: human\nApplied by: human"
        git("commit", "-qm", message)
        wanted = ("Rules: 6 -> 6 (+0 net, 1 added, 3 edited, 1 removed)", "Added: X5", "Edited: X2, X8, X10", "Removed: X1")
        check(*wanted, "Skills: 0 -> 1", "Agent definitions: 0 -> 1", "Explanation. Refs #12", "Reviewed-by: Tester")
        git("restore", str(a))
        write(b, header + "| X4 |Same|\n| X3 | Move |\n| X2 | New |\n| X6 | More |\n")
        git("add", str(b))
        git("commit", "-q", "--amend", "--no-edit")
        check("Added: X5, X6", "Explanation. Refs #12", "Reviewed-by: Tester")
        git("rm", "-q", skill, agent)
        git("commit", "-qm", "Remove sources\n\nApplied by: human")
        git("commit", "-q", "--amend", "-m", "Remove sources. Refs #12\n\nApplied by: pi, local-model:7b, effort unknown")
        check("Skills: 1 -> 0", "Agent definitions: 1 -> 0", "Remove sources. Refs #12")
        git("checkout", "-q", "main")
        git("merge", "--squash", "setup/sample")
        write(root / "tools/PROVIDER.md", header + "| X8 | ABC |\n")
        git("commit", "-q", "--no-edit")
        check("Added: X5, X6", "Edited: X2, X8, X10", "Refs #12", "Skills: 0 -> 0", "Agent definitions: 0 -> 0")
        for pattern in ("^Template growth", "X10"):
            if git("log", "--grep=" + pattern, "--format=%H") != git("rev-parse", "HEAD"):
                fail(f"growth selftest: missing {pattern} in history")
        write(a, header + "| X2 | Duplicate |\n")
        if "the rule id X2 is in use" not in sizes(expected=1):
            fail("growth selftest: missing duplicate")
        write(root / "tools/setup.lock", "project")
        git("add", "tools/setup.lock")
        git("commit", "-qm", "Downstream")
        if git("log", "-1", "--format=%B") != "Downstream":
            fail("growth selftest: changed project commit")
    print("template growth selftest passed")
