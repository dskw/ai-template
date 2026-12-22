import sys
import tempfile
from pathlib import Path

from tools import fixture
from tools._lib import ROOT, fail, run, write, write_bytes


def selftest():
    cases = {}
    old = "| Item | Source | License | Author | Attribution | Condition |\n|---|---|---|---|---|---|\n"
    header = old.replace("Condition |", "Condition | Version | Scope | Use | Paid |").replace("---|\n", "---|---|---|---|---|\n")
    item = "| tiles | registry | Custom | Studio | Credit Studio | Max 1000 users |"
    game = item + " 1 | game | commercial | no |\n"
    generator = "| engine | registry | Custom | Lab | Credit Lab | Input to tiles | 3 | generator | commercial | no |\n"
    development = "| helper | registry | MIT | | | | | development | evaluation | no |\n"
    asset = "| art/map.png | pack | CC-BY | Artist | Credit Artist | | | game | commercial | yes |\n"
    settings = '[licenses]\ncommercial = false\npaid = false\nheld = []\nfree = ["MIT"]\n'
    command = 'dependencies = "python deps.py"\n'
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        for name in ("tools/_lib.py", "tools/licenses.py"):
            write_bytes(root / name, (ROOT / name).read_bytes())
        write(root / "tools/__init__.py", "")
        write(root / "art/map.png", "sample")
        if run(["git", "init", "-q"], cwd=root)[0]:
            fail("cannot initialize license sample")

        def check(title, rows, packages, expected, policy=settings, success=True, notices=False):
            write(root / "tools/project.toml", policy + (command if packages is not None else ""))
            write(root / "docs/LICENSES.md", rows)
            write(root / "deps.py", f"import sys\nprint('diagnostic', file=sys.stderr)\nprint({packages!r})\n")
            args = [sys.executable, "-B", "-m", "tools.licenses"]
            if notices:
                args.append("notices")
            code, output = fixture.shell(args, cwd=root)
            cases[title] = code == (0 if success else 1) and expected in output and "Traceback" not in output
            return output

        check("old inventory", old + item + "\n", "tiles\tCustom", "scope, use and payment unknown")
        detached = header + game + "\n" + asset
        check("detached row", detached, None, "docs/LICENSES.md:5:", success=False)
        rejected = check("detached notice", detached, None, "outside the inventory table", success=False, notices=True)
        cases["no truncated draft"] = "Credit Studio" not in rejected
        check("quoted dependency", old + item.replace("tiles", "`tiles`") + "\n", "tiles\tCustom", "tiles: Custom")
        check("unpaired marker", old + item.replace("tiles", "`tiles") + "\n", "tiles\tCustom", "no matching row", success=False)
        check("unknown version", old + item + "\n", "tiles\tCustom\t1", "no matching row", success=False)
        check("expression change", header + game, "tiles\tMIT\t1", "no matching row", success=False)
        check("another version", header + game, "tiles\tCustom\t1\ntiles\tCustom\t2", "tiles 2", success=False)
        check("both versions", header + game + game.replace(" 1 |", " 2 |"), "tiles\tCustom\t1\ntiles\tCustom\t2", "Versions missing: 0")
        check("free with condition", header + game.replace("Custom", "MIT"), "tiles\tMIT\t1", "Max 1000 users")
        check("unknown terms", header + game.replace("Custom", "NOASSERTION"), "tiles\tNOASSERTION\t1", "known license", success=False)
        check("free choice", header, "lib\t(MIT OR Other) AND MIT", "scope and conditions remain unknown")
        packages = "alpha\tMIT\t1\nalpha\tMIT\t1\nalpha\tMIT\t2\nbeta\tMIT\ntiles\tMIT\t1\nother\tRestricted"
        summary = check("free match count", header + game, packages, "Free-list matches without inventory rows: 3.", success=False)
        cases["compact free matches"] = "alpha" not in summary and "beta" not in summary and summary.count("scope and conditions") == 1
        cases["visible mismatches"] = "tiles 1: docs/LICENSES.md" in summary and "other: docs/LICENSES.md" in summary
        check("outside list", header, "lib\tMIT AND Other", "no matching row", success=False)
        check("bad command line", header, "lib\tMIT\t1\t2", "dependencies line 1", success=False)
        check("blank license", header, "lib\t\t1", "dependencies line 1", success=False)
        report = check("missing dependencies", header, None, "Dependency coverage unconfigured")
        cases["missing assets"] = "Asset coverage unconfigured" in report and "licenses ok" not in report
        check("empty output", header, "", "returned no items")
        check("commercial", header + development, None, "evaluation only", settings.replace("commercial = false", "commercial = true"), False)
        check("unknown scope", header + game.replace("game", "other"), None, "needs Scope", success=False)
        policy = settings + 'assets = ["art/**"]\n'
        check("empty glob", header, None, "No files match", policy.replace("art/**", "art/*.jpg"))
        check("quoted asset", old + item.replace("tiles", "`art/map.png`") + "\n", None, "art/map.png: Custom", policy)
        check("asset without row", header, None, "art/map.png", policy, False)
        check("no paid items", header + asset, None, "paid license", policy, False)
        policy = policy.replace("held = []", 'held = ["art/map.png"]')
        draft = check("held asset", header + asset + generator + development + game, "engine\tCustom\t3\ntiles\tCustom\t1\nhelper\tMIT",
                      "Credit Artist", policy, notices=True)
        cases["development excluded"] = "helper (MIT)" not in draft
        cases["game credits only"] = "Credit Studio" in draft and "Credit Lab" not in draft and "2 game rows" in draft
        cases["condition"] = "Max 1000 users" in draft
        refused = check("invalid draft", header + asset, "tiles\tCustom", "no matching row", policy, False, notices=True)
        cases["no partial draft"] = "Credit Artist" not in refused
    failures = [title for title, passed in cases.items() if not passed]
    if failures:
        fail("licenses selftest failed: " + ", ".join(failures))
    print(f"licenses selftest passed: {len(cases)} checks")
