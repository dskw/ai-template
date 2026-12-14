import json
import sys
import tempfile
from pathlib import Path

from tools._lib import MILESTONES, ROOT, fail, read, run, write, write_bytes


def check_wiki():
    folder = MILESTONES / "tmp"
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        root = Path(temp)
        wiki = root / "docs/wiki"
        for name in ("tools/_lib.py", "tools/build_wiki_bundle.py", "tools/wiki/mermaid_parse.js", "vendor/mermaid.min.js", ".gitignore"):
            write_bytes(root / name, (ROOT / name).read_bytes())
        if run(["git", "init", "-q"], cwd=root)[0]:
            fail("wiki selftest: cannot create fixture")

        def command(*args, error=""):
            code, output = run([sys.executable, "-B", "-m", "tools.build_wiki_bundle", *args], cwd=root)
            if bool(code) != bool(error) or error not in output:
                fail(f"wiki selftest: expected {error or 'success'}, got {output}")

        page = "catalog/ui/load.md"
        start = "# Cards\n\n[Load](catalog/ui/load.md#read-a-card)\n"
        side = f"[Start](/README.md)\n[Load](/{page})\n"
        guide = "## Read a card\n\n![Card](../../assets/card.png)\n[Home](../../README.md#cards)\n"
        guide += "Read `External.CardRow` in [reader](../../../../src/cards.py).\n"
        guide += "The cache drops missing cards. A timeout keeps the previous card for a retry.\n"
        write(root / "src/cards.py", "def read_card(): pass\n")
        write(root / "tools/project.toml", 'wiki_names = ["External.CardRow"]\n')
        write(wiki / "README.md", start)
        write(wiki / "_sidebar.md", side)
        write(wiki / page, guide)
        authored = {
            "index.html": '<script src="assets/pages.js"></script><script src="assets/mermaid.min.js"></script>\n',
            "assets/theme.css": ".local {}\n",
            "assets/card.png": "sample picture",
            "assets/offline.js": "local();\n",
            "vendor/manual.md": "[Third party](not-a-page.md)\n",
            "extra.txt": "custom export input\n",
        }
        for name, value in authored.items():
            write(wiki / name, value)
        output = wiki / "assets/pages.js"
        write(output, "local();\n")
        command(error="authored file")
        if read(output) != "local();\n" or (wiki / "assets/mermaid.min.js").exists():
            fail("wiki selftest: wrote before resolving a collision")
        output.unlink()
        command()
        command("check")
        write(wiki / "README.md", start + "[Storage](catalog/store.md)\n")
        write(wiki / "_sidebar.md", side + "[Storage](/catalog/store.md)\n")
        write(wiki / "catalog/store.md", "# Storage\n\n[Read](ui/load.md?id=read-a-card)\n")
        command("check", error="missing or stale")
        command()
        command()
        command("check")
        export = json.loads(read(output).removeprefix("window.WIKI_PAGES = ").removesuffix(";\n"))
        if export.get(page) != guide or "catalog/store.md" not in export or "vendor/manual.md" in export:
            fail("wiki selftest: offline export missed a page or included a vendor manual")
        if any(read(wiki / name) != value for name, value in authored.items()):
            fail("wiki selftest: changed an authored file")
        for name, change, error in [
            (page, "[Missing](../missing.md)", "missing target"),
            (page, "[Here](#lost)", "missing anchor"),
            (page, "![Missing](../../assets/lost.png)", "missing target"),
            (page, "`old_reader`", "name old_reader"),
            (page, "```mermaid\ninvalid\n```", "does not parse"),
            ("other.md", "# Abandoned", "unreachable"),
        ]:
            path = wiki / name
            previous = read(path) if path.exists() else ""
            write(path, previous + change + "\n")
            command("check", error=error)
            if previous:
                write(path, previous)
            else:
                path.unlink()
        write(wiki / "index.html", authored["index.html"] + "<script>window.$docsify = { loadSidebar: true };</script>\n")
        navigation = wiki / "_sidebar.md"
        complete = read(navigation)
        for value, error in [
            (side, "missing navigation for catalog/store.md"),
            (complete.replace("/catalog/store.md", "catalog/store.md"), "root-relative"),
            (complete + "[Again](/catalog/ui/../ui/load.md)\n", "duplicate navigation"),
        ]:
            write(navigation, value)
            command("check", error=error)
        write(navigation, complete)
        command("check")
        write(wiki / "index.html", authored["index.html"])
        write(navigation, "[Load](catalog/ui/load.md)\n")
        command()
        command("check")
        write(wiki / "index.html", "<title>Custom</title>\n")
        write(output, "custom();\n")
        command()
        command("check")
        if read(output) != "custom();\n":
            fail("wiki selftest: changed an unrelated export")
