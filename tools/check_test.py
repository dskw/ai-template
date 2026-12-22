import os
import subprocess
import sys
import tempfile
from pathlib import Path

from tools import fixture
from tools._lib import ROOT, fail, write


def selftest():
    folder = ROOT / "docs/research/tmp"
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        root = Path(temp)
        env = {key: None for key in os.environ if key.startswith("GIT_")}

        def command(*args, expected=()):
            result = fixture.process(args, cwd=root, env=env)
            output = result.stdout + result.stderr
            if result.returncode != int(bool(expected)) or any(part not in output for part in expected):
                fail(f"inherited checks: {args}, expected {expected or 'success'}, got {output}")

        def git(*args):
            command("git", *args)

        def check(*args, expected=()):
            command(sys.executable, "-B", "-m", "tools.check", *args, expected=expected)

        fixture.share()
        fixture.copy(root, ("tools/vale/styles/Project/*.yml", ".vale.ini",
                            "docs/rulesets/CODE_RULES.md", "docs/rulesets/WRITING_RULES.md", "docs/rulesets/REVIEW_RULES.md"))
        git("init", "-qb", "main")
        for key, value in (("user.name", "t"), ("user.email", "t@t"), ("commit.gpgsign", "false"),
                           ("core.autocrlf", "false"), ("core.hooksPath", ".no-hooks")):
            git("config", key, value)
        write(root / "tools/project.toml", """[[language]]
name = "sample"
source = ["src"]
tests = []
extensions = [".sample"]
lint = "python lint.py"
""")
        write(root / "lint.py", """from pathlib import Path
errors = []
for path in Path("src").glob("*.sample"):
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if line.startswith("#"):
            errors.append(f"style: {path.as_posix()}:{number}: comment")
        if line == "broken":
            errors.append("invalid program")
for error in errors:
    print(error)
raise SystemExit(bool(errors))
""")
        old, moved, guide = "src/file.sample", "src/moved file.sample", "docs/guide.md"
        original = "# caf\u00e9\nplain\n"
        write(root / old, original)
        prose = "Use belt and suspenders.\n\n" + "word " * 22 + "\nend here.\n"
        write(root / guide, prose)
        example = "docs/example.md"
        fenced = "Use belt and suspenders.\n\n" + "word " * 26 + "end.\n"
        document = "```\n" + fenced + "```\n\n" + fenced
        write(root / example, document)
        write(root / "tools/notes.txt", "caf\u00e9\n")
        git("add", ".")
        git("commit", "-qm", "Before")
        check(old, guide, expected=("non-ASCII", "comment", "blocklist"))
        git("tag", "template-takeover")
        check(old, guide, example)
        write(root / example, fenced + "\n" + fenced)
        check(example, expected=("blocklist", "more than 25 words"))
        write(root / example, "# Route\n\n" + document)
        check(example)
        write(root / example, document)
        write(root / guide, prose.replace("end here", "and add five more words"))
        check(guide, expected=("more than 25 words",))
        write(root / guide, prose + "\nUse belt and suspenders again.\n")
        git("add", guide)
        check("--staged", expected=("docs/guide.md:6:",))
        write(root / guide, prose)
        check("--staged", expected=("unstaged edits",))
        git("add", guide)
        check("tools/notes.txt", expected=("non-ASCII",))
        git("mv", old, moved)
        check("--staged", moved)
        git("commit", "-qm", "Rename")
        write(root / moved, "first\n" + original)
        check(moved)
        write(root / moved, original + "broken\n")
        check("--lint-only", expected=("invalid program",))
        write(root / moved, original + "# new\n")
        check(moved, expected=("file.sample:3: comment",))
        write(root / moved, original.replace("caf", "th"))
        check(moved, expected=("non-ASCII", "comment"))
        write(root / moved, "plain\n")
        check(moved)
        git("commit", "-qam", "Fix")
        write(root / moved, original)
        check(moved, expected=("non-ASCII", "comment"))
        git("add", moved)
        check("--staged", moved, expected=("non-ASCII", "comment"))
        git("commit", "-qam", "Restore")
        check(moved, expected=("non-ASCII", "comment"))
        git("checkout", "-q", "--orphan", "unrelated")
        git("commit", "-qm", "Other history")
        check(guide, expected=("blocklist",))
        rules = root / "docs/rulesets/CODE_RULES.md"
        write(rules, rules.read_text(encoding="utf-8") + "x" * 99 + "\n")
        sizes = fixture.process([sys.executable, "-B", "-m", "tools.check", "sizes", "--since", "main"], cwd=root, env=env)
        if sizes.returncode or not sizes.stdout.startswith("Setup sizes since main:\n") or f"{rules.stat().st_size} bytes (+100," not in sizes.stdout:
            fail(f"inherited checks: the size report of a project must name its base and each change since: {sizes.stdout}{sizes.stderr}")
    print("inherited convention checks passed")
