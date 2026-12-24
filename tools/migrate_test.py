import tempfile
from pathlib import Path

from tools import migrate
from tools._lib import ROOT, Fail, fail, write
from tools.setup_archive import MANIFEST, manifest

SCRIPT = '''from pathlib import Path

MOVED = {"docs/IDEAS.md": "docs/design/IDEAS.md"}
REMOVED = ["CHANGELOG.md"]


def check(root):
    path = Path(root) / "docs/notes.md"
    return ["rewrite docs/notes.md"] if path.is_file() and "docs/IDEAS.md" in path.read_text(encoding="utf-8") else []


def apply(root):
    if check(root):
        path = Path(root) / "docs/notes.md"
        path.write_text(path.read_text(encoding="utf-8").replace("docs/IDEAS.md", "docs/design/IDEAS.md"), encoding="utf-8", newline="\\n")
'''
TABLE = "# Migration 4.5.0\n\n| Step | Condition | Action | Verification |\n|---|---|---|---|\n"
ROW = "| 1 | The wiki has a dead link. | Repair the link. | `python -m tools.migrate check` |\n"


def refused(function, *args):
    try:
        function(*args)
    except Fail as error:
        return str(error)
    return ""


def selftest():
    rules = manifest((ROOT / MANIFEST).read_bytes())
    script = SCRIPT.encode()
    files = {f"{migrate.FOLDER}{name}": b"" for name in ("3.0.0.md", "4.10.0.py", "4.5.0.md", "4.5.0.py", "5.0.0.py")}
    later = 'MOVED = {"docs/design/IDEAS.md": "docs/research/IDEAS.md"}\nREMOVED = []\ndef check(root):\n    return []\ndef apply(root):\n    pass\n'
    found = [("4.5.0", script, None), ("4.6.0", later.encode(), None)]
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder) / "project"
        write(root / "docs/IDEAS.md", "idea\n")
        write(root / "CHANGELOG.md", "old\n")
        write(root / "docs/notes.md", "See docs/IDEAS.md.\n")
        untrusted = migrate.preview(root, [("4.5.0", b"raise RuntimeError\n" + script, TABLE.encode() + ROW.encode())], False)
        hops = migrate.preview(root, found, False, {"CHANGELOG.md"})
        before = migrate.open_changes(root, "4.5.0", script)
        migrate.apply(root, "4.5.0", script)
        state = {path.relative_to(root).as_posix(): path.read_bytes() for path in root.rglob("*") if path.is_file()}
        migrate.apply(root, "4.5.0", script)
        again = {path.relative_to(root).as_posix(): path.read_bytes() for path in root.rglob("*") if path.is_file()}
        write(root / "docs/IDEAS.md", "other\n")
        both = refused(migrate.apply, root, "4.5.0", script)
        clash = migrate.preview(root, found[:1], False)
        outside = [path.name for path in Path(folder).iterdir()]
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        release = (ROOT / migrate.FOLDER / "5.0.0.py").read_bytes()
        write(root / "docs/memories/MEM-one.md", "Read `docs/DOCS_CONVENTIONS.md`, `CODE_CONVENTIONS.md` and docs/REVIEW.md.\r\n")
        write(root / "docs/PROJECT_RULES.md", "See docs/TEST_CONVENTIONS.md.\n")
        write(root / "docs/plans/M001-P001-x/plan.md", "docs/REVIEW.md\n")
        write(root / "docs/wiki/page.md", "[a](../DOCS_CONVENTIONS.md#developer-wiki) [b](../REVIEW.md) [c](../CODE_CONVENTIONS.md#x) MY_DOCS_CONVENTIONS.md\n")
        write(root / "docs/IDEAS.md", "[a](TEST_CONVENTIONS.md) [b](DOCS_CONVENTIONS.md)\n")
        migrate.apply(root, "5.0.0", release)
        migrate.apply(root, "5.0.0", release)
        memory = (root / "docs/memories/MEM-one.md").read_bytes()
        project = (root / "docs/rulesets/PROJECT_RULES.md").read_bytes()
        archive = (root / "docs/plans/M001-P001-x/plan.md").read_bytes()
        page, ideas = (root / "docs/wiki/page.md").read_bytes(), (root / "docs/IDEAS.md").read_bytes()
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        release = (ROOT / migrate.FOLDER / "5.1.0.py").read_bytes()
        write(root / "tools/project.toml", 'name = "Atlas"\n\n[commands]\nwiki = "make wiki"\n')
        write(root / "docs/rulesets/PROJECT_RULES.md", "# Project rules\n\n## Review patterns\n| Pattern |\n|---|\n")
        migrate.apply(root, "5.1.0", release)
        migrate.apply(root, "5.1.0", release)
        bindings, wiki_rules = (root / "tools/project.toml").read_bytes(), (root / "docs/rulesets/PROJECT_RULES.md").read_bytes()
        write(root / "tools/project.toml", 'wiki = "on"\n')
        migrate.apply(root, "5.1.0", release)
        kept = (root / "tools/project.toml").read_bytes()
        text = 'note = """\n[not a table]\n"""\n\n[commands]\nrun = "x"\n'
        write(root / "tools/project.toml", text)
        try:
            migrate.apply(root, "5.1.0", release)
            by_hand = ""
        except Fail as error:
            by_hand = str(error)
        untouched = (root / "tools/project.toml").read_bytes() == text.encode()
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        release = (ROOT / migrate.FOLDER / "6.2.0.py").read_bytes()
        write(root / "docs/rulesets/PROJECT_RULES.md", "# Project rules\n\n## Test rules\n| ID | Rule |\n|---|---|\n| T400 | One. |\n\n## Foreign names\n")
        migrate.apply(root, "6.2.0", release)
        migrate.apply(root, "6.2.0", release)
        work_rules = (root / "docs/rulesets/PROJECT_RULES.md").read_bytes()
    wiki = {
        "version 6.2 adds the section Work rules before the foreign names, once and keeps the rows": work_rules.count(b"## Work rules") == 1
        and work_rules.startswith(b"# Project rules\n\n## Test rules\n| ID | Rule |\n|---|---|\n| T400 | One. |\n\n## Work rules\n") and work_rules.endswith(b"|---|---|\n\n## Foreign names\n"),
        "version 5.1 binds the wiki off before the first table, once": bindings == b'name = "Atlas"\n\nwiki = "off"\n[commands]\nwiki = "make wiki"\n',
        "version 5.1 adds the section Wiki, once": wiki_rules.count(b"## Wiki") == 1 and wiki_rules.endswith(b"| Page budget | 20 |\n"),
        "version 5.1 keeps a wiki that is on": kept == b'wiki = "on"\n',
        "version 5.1 leaves bindings that a text edit would damage and asks for a hand": untouched and "by hand" in by_hand,
    }
    cases = {
        **wiki,
        "version 5 rewrites the paths of a memory": memory == b"Read `docs/rulesets/`, `CODE_RULES.md` and docs/rulesets/REVIEW_RULES.md.\r\n",
        "version 5 moves the project rules and rewrites them": project == b"See docs/rulesets/TEST_RULES.md.\n",
        "version 5 keeps a plan file": archive == b"docs/REVIEW.md\n",
        "version 5 rewrites a relative link by its anchor and keeps another name": page == b"[a](../rulesets/WIKI_RULES.md#developer-wiki) [b](../rulesets/REVIEW_RULES.md) [c](../rulesets/CODE_RULES.md#x) MY_DOCS_CONVENTIONS.md\n",
        "version 5 rewrites a link beside the old file": ideas == b"[a](rulesets/TEST_RULES.md) [b](rulesets/WRITING_RULES.md)\n",
        "versions sort by number": list(migrate.versions(files)) == [(3, 0, 0), (4, 5, 0), (4, 10, 0), (5, 0, 0)],
        "a chain covers the versions above the lock up to the target": [item[0] for item in migrate.chain(files, "4.5.0", "4.10.0")] == ["4.10.0"],
        "a chain skips the versions up to the oldest supported start": [item[0] for item in migrate.chain(files, "0.0.0", "4.5.0")] == ["4.5.0"],
        "a chain pairs a script with its instructions": migrate.chain(files, "4.4.0", "4.5.0") == [("4.5.0", b"", b"")],
        "a foreign file in the folder fails": "expected" in refused(migrate.versions, {migrate.FOLDER + "notes.txt": b""}),
        "the data of a script": migrate.declared("4.5.0", script) == ({"docs/IDEAS.md": "docs/design/IDEAS.md"}, ("CHANGELOG.md",)),
        "a computed path fails": "literal" in refused(migrate.declared, "1.0.0", script.replace(b'["CHANGELOG.md"]', b"[str(1)]")),
        "an import of the tools fails": "standard library" in refused(migrate.declared, "1.0.0", b"from tools import _lib\n" + script),
        "an import of a package fails": "standard library" in refused(migrate.declared, "1.0.0", b"import yaml\n" + script),
        "a script without apply fails": "expected MOVED" in refused(migrate.declared, "1.0.0", script.replace(b"def apply(root)", b"def other(root)")),
        "a path outside the repository fails": "unsafe" in refused(migrate.declared, "1.0.0", script.replace(b"CHANGELOG.md", b"../CHANGELOG.md")),
        "a path with two changes fails": "one change" in refused(migrate.declared, "1.0.0", script.replace(b"CHANGELOG.md", b"docs/IDEAS.md")),
        "the steps of an instruction file": migrate.steps("4.5.0", (TABLE + ROW).encode())
        == [("1", "The wiki has a dead link.", "Repair the link.", ["-m", "tools.migrate", "check"])],
        "prose below the table fails": "row 2" in refused(migrate.steps, "4.5.0", (TABLE + ROW + "Read this first.\n").encode()),
        "a step without a tool command fails": "row 1" in refused(migrate.steps, "4.5.0", (TABLE + ROW.replace("python -m tools.migrate check", "git status")).encode()),
        "a wrong step number fails": "row 1" in refused(migrate.steps, "4.5.0", (TABLE + ROW.replace("| 1 |", "| 2 |")).encode()),
        "an instruction file above its budget fails": "budget" in refused(migrate.steps, "4.5.0", (TABLE + ROW * 80).encode()),
        "the open changes before apply": before == ["move docs/IDEAS.md -> docs/design/IDEAS.md", "remove CHANGELOG.md", "rewrite docs/notes.md"],
        "apply moves, removes and rewrites": state == {"docs/design/IDEAS.md": b"idea\n", "docs/notes.md": b"See docs/design/IDEAS.md.\n"},
        "apply is safe to repeat": again == state,
        "apply writes inside the repository only": outside == ["project"],
        "a move onto a different file fails": "both exist" in both,
        "an untrusted preview runs no script": untrusted == [
            "migration 4.5.0: move docs/IDEAS.md -> docs/design/IDEAS.md", "migration 4.5.0: remove CHANGELOG.md",
            "instructions 4.5.0 step 1: The wiki has a dead link. Repair the link.",
        ],
        "a chain follows a path through two moves": migrate.paths(found, rules, rules)
        == ({"docs/research/IDEAS.md": "docs/IDEAS.md"}, {"docs/IDEAS.md", "docs/design/IDEAS.md", "CHANGELOG.md"}, {"CHANGELOG.md": "CHANGELOG.md"}),
        "a preview follows a path through two moves": hops == [
            "migration 4.5.0: move docs/IDEAS.md -> docs/design/IDEAS.md", "migration 4.5.0: remove CHANGELOG.md (local content)",
            "migration 4.6.0: move docs/design/IDEAS.md -> docs/research/IDEAS.md",
        ],
        "a preview marks a move onto a different file": clash == ["migration 4.5.0: move docs/IDEAS.md -> docs/design/IDEAS.md (conflict: the target exists)"],
        "a move of a setup file fails": "no project file" in refused(
            migrate.paths, [("4.5.0", script.replace(b"docs/IDEAS.md", b"tools/check.py"), None)], rules, rules),
        "the pending field": migrate.with_pending(b'schema = 2\npending = "4.3.0"\n', "4.5.0") == b'schema = 2\npending = "4.5.0"\n'
        and migrate.with_pending(b'schema = 2\npending = "4.5.0"\n', None) == b"schema = 2\n",
        "the shipped migrations pass the lint": not migrate.lint_errors(),
    }
    failures = [name for name, passed in cases.items() if not passed]
    if failures:
        fail("migrate selftest failed:\n" + "\n".join(failures))
    print(f"migrate selftest passed: {len(cases)} checks")
