import hashlib
import json
import re
import shutil
import urllib.request
import webbrowser

from tools._lib import DOCS, PROJECT_FILE, ROOT, fail, load_project, main, read, run as shell, tree_files, write

WIKI = DOCS / "wiki"
ASSETS = WIKI / "assets"
SUPPORT = ROOT / "tools" / "wiki"
CDN = "https://cdn.jsdelivr.net/npm/"
LIBRARIES = {
    "docsify.min.js": ("docsify@4.13.1/lib/docsify.min.js", "9123f808d3f6ad736b4a8f99944a611f87c5d4f9328030080a5c029ed5f450a5"),
    "vue.css": ("docsify@4.13.1/lib/themes/vue.css", "1f8ddcde10fe1d9f3ab60de8469ed26f9b09716fb882b225d666d4f62838de2e"),
    "mermaid.min.js": ("mermaid@11.4.1/dist/mermaid.min.js", "a43bc1afd446f9c4cc66ac5dd45d02e8d65e26fc5344ec0ef787f88d6ddb6f9e"),
    "docsify-mermaid.js": ("docsify-mermaid@2.0.1/dist/docsify-mermaid.js", "4850a5afd73684cd0b7d399f63aa71003cff754f0cdfc00de92427d5fe03b8c7"),
}
MERMAID = re.compile(r"^```mermaid\n(.*?)^```", re.M | re.S)
# the files of tools/wiki that the build copies into the wiki: the loader, the page and the dark theme
SUPPORT_FILES = (("offline.js", ASSETS / "offline.js"), ("theme.css", ASSETS / "theme.css"), ("index.html", WIKI / "index.html"))


def pages():
    files = [path for path in sorted(WIKI.rglob("*.md")) if ASSETS not in path.parents]
    return {path.relative_to(WIKI).as_posix(): read(path) for path in files}


def pages_text():
    return "window.WIKI_PAGES = " + json.dumps(pages(), indent=0, sort_keys=True) + ";\n"


def download(name):
    source, digest = LIBRARIES[name]
    with urllib.request.urlopen(CDN + source, timeout=120) as response:
        data = response.read()
    if hashlib.sha256(data).hexdigest() != digest:
        fail(f"{CDN + source}: the download does not match the pinned hash")
    if name == "vue.css":
        data = re.sub(rb"@import url\([^)]*\);", b"", data)
    ASSETS.mkdir(parents=True, exist_ok=True)
    (ASSETS / name).write_bytes(data.replace(b"\r\n", b"\n"))


def build():
    for name in LIBRARIES:
        if not (ASSETS / name).is_file():
            download(name)
    for name, target in SUPPORT_FILES:
        if not target.exists() or read(target) != read(SUPPORT / name):
            write(target, read(SUPPORT / name))
    if not (ASSETS / "pages.js").exists() or read(ASSETS / "pages.js") != pages_text():
        write(ASSETS / "pages.js", pages_text())
    print("wiki bundle written")


SYSTEM_SECTIONS = ("What it does", "How it works", "Where the code is", "How to change or extend it", "Gotchas")
LINK = re.compile(r"\]\(([^)#\s]+\.md)(?:#[^)]*)?\)")


def structure_errors():
    """The errors of the wiki structure: the sidebar and the page map list each page, each system page has the
    sections of its form in order, and each link to a page resolves."""
    texts = pages()
    names = sorted(name for name in texts if name != "_sidebar.md")
    errors = []
    listed = LINK.findall(texts.get("_sidebar.md", ""))
    for link in listed:
        if not link.startswith("/"):
            errors.append(f"docs/wiki/_sidebar.md: the path {link} must start at the root of the wiki, as /{link}")
    listed = [link.lstrip("/") for link in listed]
    for name in names:
        if listed.count(name) != 1:
            errors.append(f"docs/wiki/_sidebar.md: the sidebar must list {name} once")
    errors += [f"docs/wiki/_sidebar.md: the page {link} does not exist" for link in listed if link not in texts]
    mapped = LINK.findall(texts.get("README.md", ""))
    for name in names:
        if name != "README.md" and name not in mapped:
            errors.append(f"docs/wiki/README.md: the page map has no row for {name}")
    for name in names:
        folder = name.rsplit("/", 1)[0] + "/" if "/" in name else ""
        for link in LINK.findall(texts[name]):
            target = link.lstrip("/") if link.startswith("/") else folder + link
            parts = []
            for part in target.split("/"):
                if part == "..":
                    parts = parts[:-1]
                elif part != ".":
                    parts.append(part)
            if "/".join(parts) not in texts:
                errors.append(f"docs/wiki/{name}: the link {link} names no page")
        if not name.startswith("systems/"):
            continue
        headings = [line[3:].strip() for line in texts[name].split("\n") if line.startswith("## ")]
        found = [heading for heading in headings if heading in SYSTEM_SECTIONS]
        for section in SYSTEM_SECTIONS:
            if section not in found:
                errors.append(f"docs/wiki/{name}: the section '{section}' is missing")
        if len(found) == len(SYSTEM_SECTIONS) and tuple(found) != SYSTEM_SECTIONS:
            errors.append(f"docs/wiki/{name}: the sections must stand in the order {', '.join(SYSTEM_SECTIONS)}")
    return errors


def mermaid_errors(texts):
    blocks = [(name, block) for name, text in texts.items() for block in MERMAID.findall(text)]
    if not blocks:
        return []
    node = shutil.which("node")
    if not node:
        return ["Node.js is necessary to parse the Mermaid blocks"]
    command = [node, str(SUPPORT / "mermaid_parse.js"), str(ASSETS / "mermaid.min.js")]
    code, output = shell(command, json.dumps([block for _, block in blocks]).encode("utf-8"))
    try:
        results = json.loads(output.strip().split("\n")[-1])
    except ValueError:
        return [f"the Mermaid parser failed:\n{output}"]
    return [f"{name}: Mermaid block does not parse: {error}" for (name, _), error in zip(blocks, results) if error]


CODE_SPAN = re.compile(r"`([^`\n]+)`")
FENCE = re.compile(r"^\s*```")
CODE_NAME = re.compile(r"^[A-Za-z_]\w*(?:(?:::|\.)[A-Za-z_]\w*)*(?:<[\w:<>, ]*>)?(?:\(\))?$")
RULE_NAME = re.compile(r"^[A-Z]+-?\d+[a-z]?$")
PLACEHOLDER = re.compile(r"[<>*\[\]{}$]|://")


def looks_like_code(word):
    return "_" in word.strip("_") or word.endswith("_") or bool(re.search(r"[a-z][A-Z]|^[A-Z][A-Z0-9_]+$", word))


def path_exists(token, paths, source):
    name = token.removeprefix("./").rstrip("/")
    if name in paths or name in source:
        return True
    if "/" not in name:
        return any(path.rsplit("/", 1)[-1] == name for path in paths)
    return any(path.endswith("/" + name) for path in paths)


def reference_errors(texts, files, source, allowed, ignored=lambda path: False):
    paths = set(files)
    for name in files:
        while "/" in name:
            name = name.rsplit("/", 1)[0]
            paths.add(name)
    extensions = {name.rsplit(".", 1)[1].lower() for name in files if "." in name.rsplit("/", 1)[-1]}
    words = set(re.findall(r"\w+", source))
    errors = []
    for name, text in texts.items():
        fence = False
        for number, line in enumerate(text.split("\n"), 1):
            if FENCE.match(line):
                fence = not fence
                continue
            for token in [] if fence else (match.strip() for match in CODE_SPAN.findall(line)):
                if " " in token or token in allowed or RULE_NAME.match(token) or PLACEHOLDER.search(token):
                    continue
                last = token.rstrip("/").rsplit("/", 1)[-1]
                if "/" in token or ("." in last and last.rsplit(".", 1)[1].lower() in extensions):
                    if not path_exists(token, paths, source) and not ignored(token):
                        errors.append(f"docs/wiki/{name}:{number}: the path {token} does not exist (D2414)")
                    continue
                if not CODE_NAME.match(token):
                    continue
                for word in re.findall(r"\w+", token):
                    if not looks_like_code(word) or word in allowed or word in words:
                        continue
                    if word.endswith("_") and any(item.startswith(word) for item in words):
                        continue
                    errors.append(f"docs/wiki/{name}:{number}: the name {word} occurs in no source or test file (D2414)")
    return errors


def is_source(name):
    """Whether a file holds names that the wiki pages can name."""
    return not name.endswith((".md", ".txt")) and (not name.startswith("docs/") or name.startswith("docs/design/"))


def removed_names(diff):
    """The code names that the removed lines of the source files of a diff hold and its added lines do not, and the
    paths of its deleted source files. A rename is a deletion and an addition."""
    removed, added, paths = set(), set(), set()
    source = header = False
    for line in diff.split("\n"):
        if line.startswith("diff --git "):
            source, header = False, True
        elif line.startswith("@@"):
            header = False
        elif header and line.startswith("--- a/"):
            source = is_source(line[6:])
            if source:
                paths.add(line[6:])
        elif header and line.startswith("+++ b/"):
            paths.discard(line[6:])
            source = is_source(line[6:])
        elif not header and source and line.startswith("-"):
            removed |= {word for word in re.findall(r"\w+", line[1:]) if looks_like_code(word)}
        elif not header and source and line.startswith("+"):
            added |= set(re.findall(r"\w+", line[1:]))
    return (removed - added) | paths


def staged_removals():
    """The code names and the paths that the staged change removes."""
    code, output = shell(["git", "diff", "--cached", "-U0", "--no-color", "--no-renames", "--no-ext-diff"])
    return removed_names(output) if code == 0 else set()


def source_text():
    parts = []
    for name in tree_files():
        if not is_source(name):
            continue
        try:
            parts.append((ROOT / name).read_text(encoding="utf-8"))
        except (UnicodeDecodeError, OSError):
            continue
    return "\n".join(parts)


def wiki_names():
    return set(load_project().get("wiki_names", [])) if PROJECT_FILE.exists() else set()


def ignored(path):
    return shell(["git", "check-ignore", "-q", "--no-index", "--", path.rstrip("/")])[0] == 0


def references():
    texts = {name: text for name, text in pages().items() if name != "_sidebar.md"}
    return reference_errors(texts, tree_files(), source_text(), wiki_names(), ignored)


def check_errors(with_references=True):
    missing = [name for name in LIBRARIES if not (ASSETS / name).is_file()]
    if missing:
        return [f"docs/wiki/assets/{name} is missing, run python -m tools.build_wiki_bundle" for name in missing]
    errors = []
    if any(not target.exists() or read(target) != read(SUPPORT / name) for name, target in SUPPORT_FILES):
        errors.append("the wiki viewer files differ from tools/wiki, run python -m tools.build_wiki_bundle")
    errors += structure_errors()
    errors += references() if with_references else []
    return errors + mermaid_errors({f"docs/wiki/{name}": text for name, text in pages().items()})


SAMPLE_FILES = ["src/move.rs", "src/net/link.rs", "tests/move_test.rs", "data/guns.toml"]
SAMPLE_SOURCE = 'fn walk_speed() {}\nconst MAX_LEAD: u32 = 0;\nstruct TickInputs;\nfn bug_walk() {}\nopen("settings.yml")'
REFERENCE_CASES = [
    ("names that exist", "`src/move.rs`, `move_test.rs`, `net/link.rs`, `walk_speed()` and `TickInputs::new`", []),
    ("a deleted test file", "Run `tests/old_test.rs`.", ["page.md:3: the path tests/old_test.rs"]),
    ("a renamed function", "`walk_rate` sets the speed.", ["page.md:3: the name walk_rate"]),
    ("a name on the list", "`OUTSIDE_VAR` changes nothing.", []),
    ("a name prefix", "Each test starts with `bug_`.", []),
    ("a file that the code names", "The game writes `settings.yml`.", []),
    ("a rule id, a command and a number", "`D2409`, `cargo run -p client`, `127.0.0.1` and `move` stay.", []),
    ("a placeholder path", "`src/<module>.rs` and `data/*.toml`", []),
    ("a generated path", "The build writes `target/debug/client.exe`.", []),
    ("a code block", "```\nold_name()\n```", []),
]


def diff_text(name, old, new, removed, added):
    lines = [f"diff --git a/{name} b/{name}", f"--- {old}", f"+++ {new}", "@@ -1 +1 @@"]
    return "\n".join(lines + [f"-{line}" for line in removed] + [f"+{line}" for line in added])


REMOVAL_CASES = [
    ("a removed function", diff_text("src/move.rs", "a/src/move.rs", "b/src/move.rs", ["fn walk_speed() {}"], []), {"walk_speed"}),
    ("a renamed function", diff_text("src/move.rs", "a/src/move.rs", "b/src/move.rs", ["fn walk_speed() {}"], ["fn walk_rate() {}"]), {"walk_speed"}),
    ("a changed body", diff_text("src/move.rs", "a/src/move.rs", "b/src/move.rs", ["    walk_speed(1)"], ["    walk_speed(2)"]), set()),
    ("a moved function", diff_text("src/move.rs", "a/src/move.rs", "b/src/move.rs", ["fn walk_speed() {}"], []) + "\n" + diff_text("src/walk.rs", "/dev/null", "b/src/walk.rs", [], ["fn walk_speed() {}"]), set()),
    ("a deleted file", diff_text("src/move.rs", "a/src/move.rs", "/dev/null", ["-- a comment"], []), {"src/move.rs"}),
    ("a changed document", diff_text("docs/wiki/move.md", "a/docs/wiki/move.md", "b/docs/wiki/move.md", ["`walk_speed`"], []), set()),
    ("a new file", diff_text("src/new.rs", "/dev/null", "b/src/new.rs", [], ["fn new_name() {}"]), set()),
]


def selftest():
    failures = []
    for title, line, wanted in REFERENCE_CASES:
        texts = {"page.md": f"# Page\n\n{line}\n"}
        found = reference_errors(texts, SAMPLE_FILES, SAMPLE_SOURCE, {"OUTSIDE_VAR"}, lambda path: path.startswith("target/"))
        if len(found) != len(wanted) or not all(any(part in item for item in found) for part in wanted):
            failures.append(f"{title}: {found or 'no error'}")
    for title, diff, wanted in REMOVAL_CASES:
        if removed_names(diff) != wanted:
            failures.append(f"{title}: {removed_names(diff)}, expected {wanted}")
    if failures:
        fail("build_wiki_bundle selftest failed:\n" + "\n".join(failures))
    print(f"build_wiki_bundle selftest passed: {len(REFERENCE_CASES)} reference cases, {len(REMOVAL_CASES)} removal cases")


def run(args):
    if args == ["selftest"]:
        return selftest()
    if args == ["check"]:
        errors = check_errors()
        if errors:
            fail("\n".join(errors))
        print("wiki bundle ok")
    elif not args:
        build()
    elif args == ["open"]:
        build()
        webbrowser.open((WIKI / "index.html").as_uri())
    else:
        fail("usage: python -m tools.build_wiki_bundle [open | check | selftest]")


if __name__ == "__main__":
    main(run)
