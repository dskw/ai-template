import json
import sys
import tempfile
from pathlib import Path

from tools import fixture
from tools._lib import MILESTONES, ROOT, fail, read, run, write, write_bytes


def check_wiki():
    folder = MILESTONES / "tmp"
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        root = Path(temp)
        wiki = root / "docs/wiki"
        for name in ("tools/_lib.py", "tools/build_wiki_bundle.py", "tools/wiki_check.py", "tools/wiki_figures.py", "tools/wiki/mermaid_parse.js", ".gitignore"):
            write_bytes(root / name, (ROOT / name).read_bytes())
        write(root / "vendor/mermaid.min.js", "parser\n")
        if run(["git", "init", "-q"], cwd=root)[0]:
            fail("wiki selftest: cannot create fixture")

        def command(*args, error=""):
            code, output = fixture.shell([sys.executable, "-B", "-m", "tools.build_wiki_bundle", *args], cwd=root)
            if bool(code) != bool(error) or error not in output:
                fail(f"wiki selftest: expected {error or 'success'}, got {output}")
            return output

        page = "catalog/ui/load.md"
        start = "# Cards\n\n[Load](catalog/ui/load.md#read-a-card)\n"
        side = f"[Start](/README.md)\n[Load](/{page})\n"
        guide = "## Read a card\n\n![Card](../../assets/card.png)\n[Home](../../README.md#cards)\n"
        guide += "Read `External.CardRow` in `src/cards.py`.\n"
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
        command("check", "bundle")
        write(wiki / "README.md", start + "[Storage](catalog/store.md)\n")
        write(wiki / "_sidebar.md", side + "[Storage](/catalog/store.md)\n")
        write(wiki / "catalog/store.md", "# Storage\n\n[Read](ui/load.md?id=read-a-card)\n")
        command("check", "bundle", error="missing or stale")
        command()
        command()
        command("check", "bundle")
        export = json.loads(read(output).removeprefix("window.WIKI_PAGES = ").removesuffix(";\n"))
        if export.get(page) != guide or "catalog/store.md" not in export or "vendor/manual.md" in export:
            fail("wiki selftest: offline export missed a page or included a vendor manual")
        if any(read(wiki / name) != value for name, value in authored.items()):
            fail("wiki selftest: changed an authored file")
        (root / "vendor/mermaid.min.js").unlink()
        fixture.link(root, "vendor/mermaid.min.js")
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
            command("check", "bundle", error=error)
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
            command("check", "bundle", error=error)
        write(navigation, complete)
        command("check", "bundle")
        write(wiki / "index.html", read(wiki / "index.html") + '<script src="assets/docsify.min.js"></script>\n')
        write(wiki / "assets/docsify.min.js", "")
        write(root / "docs/spec.md", "# Storage\n\nPrivate material\n")
        outside = "[Contract](../../../spec.md#storage)\n"
        write(wiki / page, guide + outside)
        command()
        command("check", "bundle", error="outside the wiki")
        command("links", error=f"{page}: outside the wiki ../../../spec.md#storage -> #/spec?id=storage (offline and HTTP)")
        write(wiki / page, guide + "[Contract][spec]\n\n[spec]: ../../../spec.md#storage\n")
        command("links", error="outside the wiki ../../../spec.md#storage")
        if "Private material" in read(output):
            fail("wiki selftest: exported repository content")
        write(wiki / "assets/offline.js", read(ROOT / "docs/wiki/assets/offline.js"))
        write(wiki / page, guide + "[Sibling](read%20card.md#_2-steps-1) [Here](#read-a-card) [Image](../../assets/card.png) [Web](https://example.org) [Title](read%20card.md#%C3%9Cberblick)\n")
        write(wiki / "catalog/ui/read card.md", "# 2 steps\n\n## 2 steps\n\n## \u00dcberblick!\n")
        write(navigation, complete + "[Sibling](/catalog/ui/read%20card.md)\n")
        command()
        command("check", "bundle")
        for link in ("../../../spec.md#storage", "%2e%2e/../../spec.md", "../../vendor/manual.md", "read%20card.md#_2-steps-2", "lost.md"):
            write(wiki / page, guide + f"[Broken]({link})\n")
            command("links", error=f"{link} ->")
        write(wiki / page, guide + outside)
        (wiki / "catalog/ui/read card.md").unlink()
        write(wiki / "index.html", authored["index.html"])
        write(navigation, "[Load](catalog/ui/load.md)\n")
        command()
        command("check", "bundle")
        write(wiki / "index.html", "<title>Custom</title>\n")
        write(output, "custom();\n")
        command()
        command("check", "bundle")
        if read(output) != "custom();\n":
            fail("wiki selftest: changed an unrelated export")
        write(wiki / "index.html", authored["index.html"])
        output.unlink()
        check_figures(wiki, page, command)
        write(wiki / page, guide + "[Missing](../missing.md)\n")
        command("check", error="missing page plan")
        (root / "tools/project.toml").unlink()
        if "wiki off" not in command("check"):
            fail("wiki selftest: a copy without bindings and without a page plan is not off")
        write(root / "tools/project.toml", 'wiki = "off"\n')
        for mode in (["check"], ["links"], []):
            if "wiki off" not in command(*mode):
                fail("wiki selftest: a wiki that is off still ran " + " ".join(mode or ["the build"]))
        write(wiki / page, guide + "Changed while off.\n")
        command("check")
        if "Changed while off." in read(output):
            fail("wiki selftest: a check wrote the offline copy with the wiki off")
        command()
        if "Changed while off." not in read(output):
            fail("wiki selftest: the offline copy is stale after a page change with the wiki off")
        (wiki / "broken.md").write_bytes("# Broken\n".encode("utf-16"))
        if "wiki off" not in command():
            fail("wiki selftest: a page that the build cannot read fails the build with the wiki off")


def check_figures(wiki, page, command):
    manifest = wiki / "figures.json"
    capture = "screens/first card.png"
    details = {"revision": "a1b2c3", "display": "960 x 540", "prerequisites": "Empty deck", "cue": "Retry appears"}
    article = '![Retry](../../screens/first%20card.png)\n[Next](/screens/next.svg)\n`![Example](/screens/draft.png)`\n'
    write(wiki / page, read(wiki / page) + article)
    for name in (capture, "screens/next.svg", "screens/draft.png", "assets/viewer.png", "other/unused.jpg"):
        write(wiki / name, "sample picture")
    command()
    if "unused figure" in command("check", "bundle"):
        fail("wiki selftest: warned without figure directories")
    data = json.dumps({"directories": ["screens"], "captures": {capture: details}})
    write(manifest, data)
    command()
    warnings = command("check", "bundle")
    if warnings.count("unused figure") != 1 or "screens/draft.png" not in warnings or read(manifest) != data:
        fail(f"wiki selftest: wrong figure scope or changed metadata: {warnings}")
    if read(wiki / capture) != "sample picture" or "first%20card.png" not in read(wiki / "assets/pages.js"):
        fail("wiki selftest: bundle lost a capture or its link")
    for config, message in [
        ({"captures": {capture: {**details, "cue": " "}}}, "cue"),
        ({"captures": {"screens/lost.png": details}}, "missing capture"),
        ({"captures": {"screens/draft.png": details}}, "no article links"),
        ({"directories": ["../"]}, "directory"),
        ({"directories": ["assets"]}, "directory"),
        ({"directories": "screens"}, "directories"),
        ({"captures": []}, "captures"),
    ]:
        write(manifest, json.dumps(config))
        command("check", "bundle", error=message)
    write(manifest, "{")
    command("check", "bundle", error="figures.json")
