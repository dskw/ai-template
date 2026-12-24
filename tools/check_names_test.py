import subprocess
import tempfile
from pathlib import Path

from tools import check_names, migrate
from tools._lib import ROOT, fail, read, read_table, write
from tools.setup import template_checkout

ALLOWED = [("vendor/**", "*"), ("src/broker.rs", "kind")]
SOURCE = "pub struct Resource {\n    kind: ResourceKind,\n}\n"
MIGRATION = "6.0.0"
OLD_PLAN = "# Wiki page plan\n\n## Pages\n| Page | Kind | Questions |\n|---|---|---|\n| README.md | overview | |\n"


def judged(name, text, base=None):
    return check_names.judge(name, check_names.text_hits(name, text, ALLOWED), base or {})


def migration_cases():
    script = (ROOT / migrate.FOLDER / f"{MIGRATION}.py").read_bytes()
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        subprocess.run(["git", "init", "-q"], cwd=root, check=True)
        write(root / "docs/WIKI_PLAN.md", OLD_PLAN)
        write(root / "src/resource.rs", SOURCE)
        write(root / "tests/save_test.py", "def test_save(kind):\n    return kind\n")
        write(root / "docs/design/GAME.md", "# Game\n\nEach kind of unit has a cost.\n")
        write(root / "tools/project.toml", '[[language]]\nname = "rust"\nsource = ["src"]\ntests = ["tests"]\n')
        write(root / "tools/local.py", "kind = 1\n")
        write(root / "docs/milestones/archive/M001.md", "# M001\n\nA kind of record.\n")
        before = migrate.open_changes(root, MIGRATION, script)
        migrate.apply(root, MIGRATION, script)
        plan = read(root / "docs/WIKI_PLAN.md")
        rows = read_table(read(root / check_names.BASELINE), "Hits", check_names.HEADER, check_names.BASELINE)
        found = {(row["Path"], row["Name"], row["Count"], row["Owner"], row["Proposal"]) for row in rows}
        base = check_names.baseline(root)
        migrate.apply(root, MIGRATION, script)
        return [
            ("the migration names both open changes", len(before) == 2),
            ("the migration renames the column of the page plan", "| Page | Type | Questions |" in plan and "Kind" not in plan),
            ("the migration lists each hit with its owner and its proposal", found == {
                ("src/resource.rs", "`kind`", "1", "project code", "`resource_type`"),
                ("src/resource.rs", "`ResourceKind`", "1", "project code", "`ResourceType`"),
                ("tests/save_test.py", "`kind`", "2", "project tests", "`save_type`"),
                ("docs/design/GAME.md", "`kind`", "1", "project documents", "`type`"),
            }),
            ("the check reads the list as open renames", judged("src/resource.rs", SOURCE, base) == ([], [(2, "kind"), (2, "ResourceKind")])),
            ("a second run changes nothing", check_names.baseline(root) == base and not migrate.open_changes(root, MIGRATION, script)),
        ]


def project_cases():
    setup = "## Foreign names\n| Path | Name | Owner |\n|---|---|---|\n| vendor/** | * | Vendored code |\n"
    rows = "| src/io.rs | `ErrorKind` | The standard library |\n| Cargo.toml | `kind` | The manifest format |\n| LICENSE | * | The license text |\n"
    source = "use std::io::ErrorKind;\n"
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        write(root / check_names.RULES, setup)
        write(root / check_names.PROJECT, "# Project rules\n")
        plain = check_names.foreign(root)
        write(root / check_names.PROJECT, "# Project rules\n\n" + setup.split("| vendor")[0] + rows)
        allowed = check_names.foreign(root)
    return [
        ("a project file without the table adds no foreign name", plain == [("vendor/**", "*")] and check_names.text_hits("src/io.rs", source, plain) == {"ErrorKind": [1]}),
        ("a library type of the project table passes", check_names.text_hits("src/io.rs", source, allowed) == {}),
        ("a manifest field and a license text of the project table pass",
         check_names.text_hits("Cargo.toml", 'kind = "lib"\n', allowed) == {} and check_names.text_hits("LICENSE", "WITHOUT WARRANTY OF ANY KIND\n", allowed) == {}),
        ("the project file can hold the names of its rows and no other", check_names.text_hits(check_names.PROJECT, rows + "Each kinds row.\n", allowed) == {"kinds": [4]}),
    ]


def selftest():
    errors, opened = judged("src/resource.rs", SOURCE)
    row = {"Count": "1"}
    cases = [
        ("a field with the word fails with a qualified name", len(errors) == 2 and not opened
         and errors[0].startswith("src/resource.rs:2: the name kind ") and errors[0].endswith("use for example resource_type")),
        ("a type with the word gets the word type", errors[1].endswith("use for example ResourceType")),
        ("a foreign name of the table passes", judged("src/broker.rs", 'owner["kind"]\n') == ([], [])),
        ("another name of that file fails", len(judged("src/broker.rs", "owner_kinds = []\n")[0]) == 1),
        ("a foreign file passes", judged("vendor/chart.js", "loadKind(kind)") == ([], [])),
        ("a record of a plan passes", judged("docs/plans/archive/M001-P001-save/plan.md", "Each kind of row.") == ([], [])),
        ("another word passes", judged("docs/guide.md", "Mankind kindly reads the unkind kindle.") == ([], [])),
        ("an option, a constant and a compound name fail",
         [token for _, token in check_names.hits("--kind MUST_FAIL_KINDS triggerKind display_kind Kinds")] == ["kind", "MUST_FAIL_KINDS", "triggerKind", "display_kind", "Kinds"]),
        ("the proposals keep the case", [check_names.proposal(token, "tools/page.py") for token in ("MUST_FAIL_KINDS", "triggerKind", "KIND", "kinds")]
         == ["MUST_FAIL_TYPES", "triggerType", "PAGE_TYPE", "page_types"]),
        ("a document gets the bare word", check_names.proposal("kind", "docs/guide.md") == "type"),
        ("a hit of the baseline is open", judged("src/a.py", "kind = 1\n", {("src/a.py", "kind"): row}) == ([], [(1, "kind")])),
        ("a hit above the baseline fails", len(judged("src/a.py", "kind = kind\n", {("src/a.py", "kind"): row})[0]) == 2),
        *project_cases(),
        *migration_cases(),
    ]
    if template_checkout():
        found = check_names.check()
        cases.append(("the template holds the word only in the rule and in the foreign names", found == ([], [])))
    failures = [title for title, passed in cases if not passed]
    if failures:
        fail("check_names selftest failed:\n" + "\n".join(failures))
    print(f"check_names selftest passed: {len(cases)} cases")
