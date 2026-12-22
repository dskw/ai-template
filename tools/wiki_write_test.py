import json
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

from tools import fixture, milestone_create
from tools._lib import MILESTONES, ROOT, fail, read, run, write, write_bytes
from tools.recovery_test import BINDINGS
from tools.wiki_write import IGNORE, IGNORE_LINE, PLAN, REPAIR_HINT, STARTER, SUBJECT, VIEWER, bound_off, moved, starter, starter_name

PAGE = "docs/wiki/systems/store.md"


def starter_files():
    found = {STARTER + name: data for name, data in starter().items()}
    if found:
        return found
    code, output = run(["git", "ls-files", "-z", "--", "docs/wiki", PLAN], cwd=ROOT)
    if code:
        fail(f"wiki_write selftest: cannot list the starter wiki:\n{output}")
    return {starter_name(name): (ROOT / name).read_bytes() for name in output.split("\0") if name and starter_name(name)}


def binding_cases():
    table = '[commands]\nwiki = "none"\n'
    pairs = [("src/old/move.py", "src/new/move.py")]
    return {
        "a renamed file gives its new path to a citation of its end": moved("old/move.py", pairs) == "src/new/move.py" and moved("./move.py", pairs) == "src/new/move.py",
        "a name that a renamed file shares with another removed or renamed file gives no new path": (
            moved("move.py", [("lib/move.py", None), *pairs]) is None and moved("move.py", [("lib/move.py", "lib/shift.py"), *pairs]) is None),
        "a renamed folder gives its new path": moved("src/old/", pairs) == "src/new" and moved("src/other.py", pairs) is None,
        "a binding without the key gets the line before the first table": bound_off('ci = "none"\n' + table) == 'ci = "none"\nwiki = "off"\n' + table,
        "a binding with the key on changes its line": bound_off('wiki = "on"\nci = "none"\n' + table) == 'wiki = "off"\nci = "none"\n' + table,
        "a binding that is off stays": bound_off('wiki = "off"\n' + table) == 'wiki = "off"\n' + table,
        "a starter page maps into the starter folder": starter_name("docs/wiki/start/setup.md") == STARTER + "wiki/start/setup.md",
        "a viewer file is no starter page": starter_name("docs/wiki/assets/theme.css") is None and starter_name("docs/wiki/index.html") is None,
    }


def window_cases(root, command):
    """The read guard of a search, and the review window of the milestone review, in a main repository without a plan."""

    def tool(*args, refused=""):
        return command(sys.executable, "-B", "-m", "tools.wiki_write", *args, refused=refused)

    def search(name, refused=False, **values):
        data = json.dumps({"tool_name": name, "cwd": str(root), "tool_input": values})
        result = subprocess.run([sys.executable, "-B", "-m", "tools.wiki_write", "read"], cwd=root, input=data, capture_output=True, encoding="utf-8", errors="replace")
        return (result.returncode == 2 and "output for people" in result.stderr) if refused else result.returncode == 0

    def save(title):
        command("git", "add", ".")
        command("git", "commit", "-qm", title)

    errors = [sys.executable, "-B", "-c", "from tools import wiki_write; print(wiki_write.ignore_errors())"]
    cases = {"a project without the ignore line fails the check": IGNORE in command(*errors)}
    write_bytes(root / IGNORE, (ROOT / IGNORE).read_bytes())
    cases["the ignore file of the template keeps the wiki out of a search above it"] = command(*errors) == "[]" and IGNORE_LINE in read(ROOT / IGNORE).split("\n")
    cases["a search without a glob passes the hook"] = search("Grep", pattern="Trailhead") and search("Grep", pattern="docs/wiki", path="docs")
    cases["a search with a glob outside the wiki passes the hook"] = search("Grep", pattern="x", glob="**/*.md tools/**") and search("Glob", pattern="**/*.md")
    cases["a search whose glob matches the wiki folder is a read"] = search("Grep", True, pattern="x", glob="docs/**") and search("Glob", True, pattern="**/*")
    cases["a search whose glob selects the wiki folder by name, braces or a class is a read"] = (
        search("Grep", True, pattern="x", glob="*") and search("Grep", True, pattern="x", glob="{docs,src}/**")
        and search("Grep", True, pattern="x", glob="doc[s]/**") and search("Grep", pattern="x", glob="*.{md,py}"))
    cases["a search whose glob starts in the wiki folder is a read"] = (
        search("Grep", True, pattern="x", glob="*.py, docs/wiki/**/*.md") and search("Grep", True, pattern="x", path="docs", glob="wiki/start/*.md")
        and search("Glob", True, pattern="docs/wiki/**") and search("Glob", True, pattern="systems/*.md", path="docs/wiki")
    )
    tool("open", "review", refused="no open milestone")
    milestone = root / "docs/milestones/M001-route.md"
    text = milestone_create.TEMPLATE.format(id="M001", name="route", date="2026-01-01", title="Route").replace("draft", "open")
    write(milestone, text.replace("\n\n## Bugs", "\n| F01 | Route | new | TEST route passes | | open |\n\n## Bugs"))
    save("Milestone created: M001")
    tool("open", "review", refused="Ask the user")
    tool("open", "review", "--answer", "no", refused="the wiki window stays closed")
    cases["a milestone with an open feature opens no review window without the yes of the user"] = tool("state") == "closed" and search("Read", True, file_path=PAGE)
    tool("open", "review", "--answer", "yes")
    cases["the review window of the user opens the wiki for reads"] = tool("state") == "review" and search("Read", file_path=PAGE) and search("Glob", pattern="docs/wiki/**")
    write(milestone, read(milestone).replace("| open |", "| **done** |"))
    save("Feature done")
    cases["a review window ends at the next commit"] = tool("state") == "closed" and search("Read", True, file_path=PAGE)
    cases["a milestone that waits for its close opens the review window"] = "wiki window open: review" in tool("open", "review") and tool("state") == "review"
    tool("close")
    command("git", "rm", "-q", "--", "docs/milestones/M001-route.md")
    save("Milestone removed")
    tool("open", "repair", "--answer", "yes", refused="no stale citation")
    command("git", "mv", "data/routes.toml", "data/ways.toml")
    stale = "docs/wiki/README.md:3: the path data/routes.toml does not exist (D2414)"
    code, output = fixture.shell([sys.executable, "-B", "-m", "tools.check", "docs/wiki/README.md"], cwd=root)
    cases["the check of a stale citation outside a plan names the repair window"] = code == 1 and stale in output and REPAIR_HINT in output
    tool("open", "repair", refused="Ask the user")
    tool("open", "repair", "--answer", "no", refused="the wiki window stays closed")
    cases["a repair window stays closed without the yes of the user"] = tool("state") == "closed"
    cases["the repair window lists the stale citation with its new path"] = f"each one: 1\n{stale}, now data/ways.toml" in tool("open", "repair", "--answer", "yes") and tool("state") == "repair"
    write(root / "docs/wiki/README.md", read(root / "docs/wiki/README.md").replace("routes.toml", "ways.toml"))
    save("Routes renamed")
    tool("close")
    return cases


def selftest():
    cases = binding_cases()
    folder = MILESTONES / "tmp"
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        root = Path(temp)

        def command(*args, refused=""):
            code, output = fixture.shell(args, cwd=root)
            if bool(code) != bool(refused) or refused not in output:
                fail(f"wiki_write selftest: {args}, expected {refused or 'success'}, got {output}")
            return output.strip()

        def switch(*args, refused=""):
            return command(sys.executable, "-B", "-m", "tools.wiki_write", "off", *args, refused=refused)

        def tracked(revision="HEAD"):
            return set(command("git", "ls-tree", "-r", "--name-only", revision, "--", "docs/wiki").splitlines())

        fixture.share()
        fixture.copy(root, ("tools/wiki/*", "docs/rulesets/*.md", ".gitignore"))
        write(root / "vendor/mermaid.min.js", "parser\n")
        viewer = {f"docs/wiki/{name}" for name in VIEWER if (ROOT / "docs/wiki" / name).is_file() and name != "assets/mermaid.min.js"}
        for name in viewer:
            write_bytes(root / name, (ROOT / name).read_bytes())
        default = starter_files()
        for name, data in default.items():
            write_bytes(root / name, data)
        wanted = {"docs/" + name.removeprefix(STARTER): data for name, data in default.items()}
        write(root / "tools/project.toml", BINDINGS)
        write(root / "docs/wiki/README.md", "# Hilltop Atlas\n\nSee the [glossary](start/glossary.md) and the [store](systems/store.md) of `data/routes.toml`.\n")
        write(root / "data/routes.toml", 'first = "north"\n')
        write(root / "docs/wiki/start/glossary.md", "# Glossary\n\n| Term | Meaning |\n|---|---|\n| Trailhead | The start of a route. |\n")
        write(root / PAGE, "# Store\n\n![Store](../assets/shots/store.png)\n")
        write(root / "docs/wiki/_sidebar.md", "- [Overview](/README.md)\n- [Glossary](/start/glossary.md)\n- [Store](/systems/store.md)\n")
        write_bytes(root / "docs/wiki/assets/shots/store.png", b"\x89PNG\r\n")
        write(root / "docs/wiki/figures.json", '{"directories": ["assets/shots"]}\n')
        write(root / PLAN, "# Wiki page plan\n\n## Pages\n| Page | Type | Questions |\n|---|---|---|\n| README.md | overview | |\n| systems/store.md | system | How does the store save a route? |\n")
        command("git", "init", "-qb", "main")
        for key, value in (("user.name", "Setup"), ("user.email", "test@example.invalid"), ("commit.gpgsign", "false"),
                           ("core.hooksPath", ".no-hooks"), ("core.excludesFile", ".gitignore")):
            command("git", "config", key, value)
        command("git", "add", ".")
        command("git", "commit", "-qm", "Project initialized")
        cases.update(window_cases(root, command))
        before = command("git", "rev-parse", "HEAD")
        pages = tracked()
        switch(refused="Ask the user")
        switch("--answer", "no", refused="the wiki stays as it is")
        cases["a switch without the yes of the user changes nothing"] = (
            command("git", "rev-parse", "HEAD") == before and not command("git", "tag", "--list") and not command("git", "status", "--porcelain")
        )
        output = switch("--answer", "yes")
        tags = command("git", "tag", "--list", "wiki/*").splitlines()
        cases["one new tag holds the pages"] = len(tags) == 1 and command("git", "rev-parse", tags[0] + "^{commit}") == before and tracked(tags[0]) == pages and PAGE in pages
        cases["one commit names the tag"] = (
            command("git", "rev-list", "--count", f"{before}..HEAD") == "1" and command("git", "log", "-1", "--format=%s") == SUBJECT + tags[0] and tags[0] in output
        )
        cases["the wiki folder equals the template default"] = (
            tracked() == viewer | {name for name in wanted if name != PLAN}
            and all((root / name).read_bytes() == data for name, data in wanted.items())
            and all((root / name).read_bytes() == (ROOT / name).read_bytes() for name in viewer)
            and not (root / "docs/wiki/systems").exists() and not (root / "docs/wiki/assets/shots").exists()
        )
        cases["the page plan is the starter plan"] = command("git", "show", "HEAD:" + PLAN) == wanted[PLAN].decode("utf-8").strip()
        cases["the binding is off and the work tree is clean"] = tomllib.loads(read(root / "tools/project.toml"))["wiki"] == "off" and not command("git", "status", "--porcelain")
        cases["the offline page data holds no old page"] = "Hilltop Atlas" not in read(root / "docs/wiki/assets/pages.js")
        cases["the wiki check passes"] = "wiki off" in command(sys.executable, "-B", "-m", "tools.build_wiki_bundle", "check")
        write(root / "tools/project.toml", read(root / "tools/project.toml").replace('wiki = "off"', 'wiki = "on"'))
        cases["the starter state passes the wiki check with the wiki on"] = "wiki bundle ok" in command(sys.executable, "-B", "-m", "tools.build_wiki_bundle", "check")
        command("git", "checkout", "-q", "--", "tools/project.toml")
        cases["a second switch finds the starter state"] = (
            "holds the starter state" in switch("--answer", "yes") and command("git", "rev-list", "--count", f"{before}..HEAD") == "1"
            and command("git", "tag", "--list", "wiki/*").splitlines() == tags
        )
    failures = [title for title, passed in cases.items() if not passed]
    if failures:
        fail("wiki_write selftest failed:\n" + "\n".join(failures))
    print(f"wiki_write selftest passed: {len(cases)} checks")
