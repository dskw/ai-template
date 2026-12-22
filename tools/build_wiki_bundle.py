import json
import posixpath
import re
import shutil
import string
import webbrowser
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlsplit

from tools._lib import DOCS, PROJECT_FILE, ROOT, WIKI_OFF, Fail, fail, load_project, main, read, run as shell, tree_files, wiki_off, write_bytes

WIKI = DOCS / "wiki"
ASSETS = WIKI / "assets"
SUPPORT = ROOT / "tools" / "wiki"
PARSER = ROOT / "vendor" / "mermaid.min.js"
LIBRARIES = ("docsify.min.js", "vue.css", "mermaid.min.js", "docsify-mermaid.js")
MERMAID = re.compile(r"^[ \t]*```mermaid[ \t]*\n(.*?)^[ \t]*```", re.M | re.S)
EXCLUDED = {"assets", "vendor", "vendored", "third_party", "third-party", "node_modules"}
LINK = re.compile(r'!?\[[^\]\n]*\]\(\s*(<[^>]+>|(?:[^\s()]|\([^()]*\))+)(?:\s+["\'][^)]*)?\s*\)|<(?:a|img)\b[^>]*?\b(?:href|src)\s*=\s*["\']([^"\']+)', re.I)
VIEWER_LINK = re.compile(r'<(?:script|link)\b[^>]*?\b(?:src|href)\s*=\s*["\']([^"\']+)', re.I)
HEADING = re.compile(r"^ {0,3}#{1,6}\s+(.+)$", re.M)
DEFINITION = re.compile(r"^ {0,3}\[([^\]\n]+)\]:\s*(<[^>]+>|\S+).*?$", re.M)
REFERENCE = re.compile(r"(!?)\[([^\]\n]+)\](?:\[([^\]\n]*)\])?(?!\()")
EXTERNAL = re.compile(r"^(?:[a-z][\w+.-]*:|//)", re.I)
SLUG_PUNCTUATION = re.compile(r"[\u2000-\u206f\u2e00-\u2e7f" + re.escape(string.punctuation.replace("-", "").replace("_", "")) + "]")
EXPLICIT_ID = re.compile(r"""<[^>]*?\sid=["']([^"']+)["']""", re.I)
FENCED = re.compile(r"^ {0,3}(`{3,}|~{3,})[^\n]*\n.*?^ {0,3}\1[ \t]*$|<!--.*?-->", re.M | re.S)


def article(name):
    return name.endswith(".md") and not EXCLUDED.intersection(Path(name).parts[:-1])


def pages():
    texts = {}
    for path in sorted(WIKI.rglob("*.md")):
        name = path.relative_to(WIKI).as_posix()
        if path.is_file() and article(name):
            if not path.resolve().is_relative_to(WIKI):
                fail(f"docs/wiki/{name}: page outside the wiki")
            texts[name] = read(path)
    return texts


def pages_text(texts):
    return "window.WIKI_PAGES = " + json.dumps(texts, indent=0, sort_keys=True) + ";\n"


def generated(text):
    try:
        data = json.loads(text.removeprefix("window.WIKI_PAGES = ").removesuffix(";\n"))
    except ValueError:
        return False
    return isinstance(data, dict) and all(key.endswith(".md") and isinstance(value, str) for key, value in data.items()) and pages_text(data) == text


def bundle(texts, *, refresh=False):
    index = WIKI / "index.html"
    viewer = read(index) if index.is_file() else ""
    assets = {urlsplit(link).path.removeprefix("./") for link in VIEWER_LINK.findall(viewer)}
    sidebar = "assets/pages.js" in assets and re.search(r"loadSidebar\s*:\s*true", viewer)
    errors = [] if refresh else structure_errors(texts, sidebar, "assets/docsify.min.js" in assets)
    if "assets/pages.js" not in assets:
        return errors
    output = ASSETS / "pages.js"
    parser = ASSETS / PARSER.name
    pending = {}
    if ASSETS.resolve() != ASSETS or output.is_symlink() or parser.is_symlink() or (ASSETS.exists() and not ASSETS.is_dir()):
        return errors + ["docs/wiki/assets: refusing a linked bundle path"]
    if sidebar and "_sidebar.md" not in texts:
        errors.append("docs/wiki/_sidebar.md: missing navigation")
    for name in assets:
        if name.startswith("assets/") and name not in ("assets/pages.js", "assets/mermaid.min.js") and not (WIKI / name).is_file():
            errors.append(f"docs/wiki/index.html: missing {name}")
    if "assets/mermaid.min.js" in assets and not parser.is_file():
        if parser.exists() or not PARSER.is_file():
            errors.append(f"{parser}: cannot install {PARSER}")
        else:
            pending[parser] = PARSER.read_bytes()
    if shell(["git", "ls-files", "--error-unmatch", "--", "docs/wiki/assets/pages.js"])[0] != 1:
        return errors + ["docs/wiki/assets/pages.js: refusing to replace a tracked file"]
    if output.exists():
        try:
            current = read(output) if output.is_file() else ""
        except UnicodeDecodeError:
            current = ""
        if not generated(current):
            return errors + ["docs/wiki/assets/pages.js: refusing to replace an authored file"]
    else:
        current = None
    expected = pages_text(texts)
    if current != expected:
        pending[output] = expected.encode("utf-8")
    for path in pending:
        temp = path.with_name(path.name + ".tmp")
        if temp.exists() or temp.is_symlink():
            errors.append(f"{temp}: bundle output collision")
        if not refresh:
            errors.append(f"{path}: missing or stale, run python -m tools.build_wiki_bundle")
    if not errors:
        for path, data in pending.items():
            write_bytes(path, data)
    return errors


def build():
    errors = bundle(pages(), refresh=True)
    if errors:
        fail("\n".join(errors))
    print("wiki bundle ready")


def anchors(text, starter=False):
    found = set(EXPLICIT_ID.findall(text))
    if not starter:
        found.update(re.findall(r"(?:\{#|:id=)([\w.-]+)", text))
    counts = {}
    for title in HEADING.findall(text):
        title = re.sub(r"\[([^]]+)\]\([^)]+\)", r"\1", title)
        if not starter:
            slug = re.sub(r"[^\w -]", "", title.lower()).strip().replace(" ", "-")
            key = slug
            count = 0
            while key in found:
                count += 1
                key = f"{slug}-{count}"
            found.add(key)
            continue
        explicit = re.search(r"(?:^|\s):id=([^\s]+)", title)
        title = explicit[1] if explicit else re.sub(r"\s+#+\s*$", "", title)
        title = re.sub(r"<[^>]+>", "", title.strip())
        title = re.sub("[A-Z]+", lambda match: match[0].lower(), title)
        slug = SLUG_PUNCTUATION.sub("", title)
        slug = re.sub(r"^([0-9])", r"_\1", re.sub(r"[\s-]+", "-", slug))
        count = counts.get(slug, 0)
        counts[slug] = count + 1
        found.add(f"{slug}-{count}" if count else slug)
    return found


def local_links(text):
    text = CODE_SPAN.sub("", FENCED.sub("", text))
    definitions = {}
    for label, target in DEFINITION.findall(text):
        definitions.setdefault(" ".join(label.lower().split()), target.strip("<>"))
    text = DEFINITION.sub("", text)
    for match in LINK.finditer(text):
        link = (match[1] or match[2]).strip("<>")
        if not EXTERNAL.match(link):
            yield link, match[0].lower().startswith(("!", "<img"))
    if definitions:
        for image, text_label, ref in REFERENCE.findall(LINK.sub("", text)):
            link = definitions.get(" ".join((ref or text_label).lower().split()))
            if link and not EXTERNAL.match(link):
                yield link, bool(image)


def starter_target(name, link, image, ids, asset_links):
    url = urlsplit(link)
    path = unquote(url.path)
    base = "" if path.startswith("/") else posixpath.dirname(name)
    key = posixpath.normpath(posixpath.join(base, path.lstrip("/"))) if path else name
    anchor = unquote(url.fragment) or parse_qs(url.query).get("id", [""])[0]
    asset = image or (posixpath.splitext(key)[1] not in ("", ".md") and not path.endswith("/"))
    if not asset:
        if path.endswith("/") or path in (".", ".."):
            key = posixpath.normpath(key + "/README.md")
        elif not key.endswith(".md"):
            key += ".md"
    destination = quote(posixpath.normpath("/" + key).lstrip("/"))
    route = destination if asset else "#/" + destination.removesuffix(".md") + ("?id=" + quote(anchor) if anchor else "")
    target = WIKI / key
    reason = ""
    repair = "link to a wiki page or asset"
    if any(c in path for c in ("\\", ":", "?", "#", "%", "//", "\0")) or re.search(r"%2f", link, re.I):
        reason = "unsupported path"
    elif key.startswith("../") or not target.resolve().is_relative_to(WIKI):
        reason = "outside the wiki"
        repair = "teach the rule here and cite the repository path or a verified web URL"
    elif asset:
        if not target.is_file():
            reason = "missing target"
        elif not image and not asset_links:
            reason = "unsupported asset link"
            repair = "merge the starter assets/offline.js or embed the image"
    elif key not in ids or key == "_sidebar.md":
        reason = "missing target"
    elif anchor and anchor not in ids[key]:
        reason = "missing anchor"
        repair = "use the heading id from the rendered article"
    error = f"docs/wiki/{name}: {reason} {link} -> {route} (offline and HTTP), {repair}" if reason else ""
    return None if asset else key, error


def structure_errors(texts, sidebar=False, starter=False):
    errors = []
    links = {name: set() for name in texts}
    ids = {name: anchors(FENCED.sub("", text), starter) for name, text in texts.items()}
    script = ASSETS / "offline.js"
    asset_links = starter and script.is_file() and "wikiAssetLinks" in read(script)
    for name, text in texts.items():
        for link, image in local_links(text):
            url = urlsplit(link)
            if starter:
                key, error = starter_target(name, link, image, ids, asset_links)
                if error:
                    errors.append(error)
            else:
                path = unquote(url.path)
                page = WIKI / name
                base = WIKI if path.startswith("/") else page.parent
                target = (base / path.lstrip("/") if path else page).resolve()
                if target.is_relative_to(ROOT) and target.is_dir() and (target / "README.md").is_file():
                    target = (target / "README.md").resolve()
                if not target.is_relative_to(ROOT) or not target.exists() or (path.endswith(".md") and not target.is_file()):
                    errors.append(f"docs/wiki/{name}: missing target {link}")
                    continue
                key = target.relative_to(WIKI).as_posix() if target.is_relative_to(WIKI) else None
                anchor = unquote(url.fragment) or parse_qs(url.query).get("id", [""])[0]
                if anchor and target.is_file() and target.suffix == ".md":
                    target_ids = ids[key] if key in ids else anchors(FENCED.sub("", read(target)))
                    if anchor not in target_ids:
                        errors.append(f"docs/wiki/{name}: missing anchor {link}")
            if key in texts:
                if sidebar and name == "_sidebar.md":
                    if not url.path.startswith("/"):
                        errors.append(f"docs/wiki/{name}: use a root-relative path for {key}")
                    if key in links[name]:
                        errors.append(f"docs/wiki/{name}: duplicate navigation for {key}")
                links[name].add(key)
    if "README.md" not in texts:
        errors.append("docs/wiki/README.md: missing overview")
    if sidebar and "_sidebar.md" in texts:
        for key in sorted(texts.keys() - links["_sidebar.md"] - {"_sidebar.md"}):
            errors.append(f"docs/wiki/_sidebar.md: missing navigation for {key}")
    seen, pending = set(), ["README.md"]
    while pending:
        name = pending.pop()
        seen.add(name)
        pending.extend(links.get(name, set()) - seen)
    for name in sorted(texts.keys() - seen - {"_sidebar.md"}):
        errors.append(f"docs/wiki/{name}: unreachable from README.md")
    return errors


def mermaid_errors(texts):
    blocks = [(name, block) for name, text in texts.items() for block in MERMAID.findall(text)]
    if not blocks:
        return []
    node = shutil.which("node")
    if not node:
        return ["Node.js is necessary to parse the Mermaid blocks"]
    command = [node, str(SUPPORT / "mermaid_parse.js"), str(PARSER)]
    code, output = shell(command, json.dumps([block for _, block in blocks]).encode("utf-8"))
    try:
        results = json.loads(output.strip().split("\n")[-1])
    except ValueError:
        return [f"the Mermaid parser failed:\n{output}"]
    if code or not isinstance(results, list) or len(results) != len(blocks):
        return [f"the Mermaid parser failed:\n{output}"]
    return [f"{name}: Mermaid block does not parse: {error}" for (name, _), error in zip(blocks, results) if error]


CODE_SPAN = re.compile(r"`([^`\n]+)`")
FENCE = re.compile(r"^\s*```")
CODE_NAME = re.compile(r"^[A-Za-z_]\w*(?:(?:::|\.)[A-Za-z_]\w*)*(?:<[\w:<>, ]*>)?(?:\(\))?$")
RULE_NAME = re.compile(r"^[A-Z]+-?\d+[a-z]?$")
PLACEHOLDER = re.compile(r"[<>*\[\]{}$]|://")


def looks_like_code(word):
    return "_" in word.strip("_") or word.endswith("_") or bool(re.search(r"[a-z][A-Z]|^[A-Z][A-Z0-9_]+$", word))


def path_exists(token, paths, source, page):
    name = token.removeprefix("./").rstrip("/")
    if name in paths or name in source:
        return True
    if token.startswith(("./", "../")):
        target = (WIKI / page).parent.joinpath(token).resolve()
        return target.is_relative_to(ROOT) and target.relative_to(ROOT).as_posix() in paths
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
                    if not path_exists(token, paths, source, name) and not ignored(token):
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
    return name != "vendor/mermaid.min.js" and not name.endswith((".md", ".txt")) and (not name.startswith("docs/") or name.startswith("docs/design/"))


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


def stale(texts=None):
    if wiki_off():
        return []
    articles = {name: text for name, text in (pages() if texts is None else texts).items() if name != "_sidebar.md"}
    return reference_errors(articles, tree_files(), source_text(), wiki_names(), ignored)


def check_errors(with_references=True, warnings=None, rules=True):
    """The errors of the wiki. `warnings` is a list that receives the guidance of the page check. `rules` adds the page plan and the page
    types. A wiki that is off has no error."""
    from tools import wiki_check
    from tools.wiki_figures import figure_errors

    if wiki_off():
        return []
    texts = pages()
    errors = bundle(texts)
    if rules:
        found, guidance = wiki_check.wiki_check(wiki_names())
        errors += found
        if warnings is not None:
            warnings += guidance
    errors += figure_errors(WIKI, texts, local_links)
    if with_references:
        errors += stale(texts)
    return errors + mermaid_errors({f"docs/wiki/{name}": text for name, text in texts.items()})


SAMPLE_FILES = ["src/move.rs", "src/net/link.rs", "tests/move_test.rs", "data/guns.toml"]
SAMPLE_SOURCE = 'fn walk_speed() {}\nconst MAX_LEAD: u32 = 0;\nstruct TickInputs;\nfn bug_walk() {}\nopen("settings.yml")'
REFERENCE_CASES = [
    ("names that exist", "`src/move.rs`, `move_test.rs`, `net/link.rs`, `walk_speed()` and `TickInputs::new`", []),
    ("a deleted test file", "Run `tests/old_test.rs`.", ["page.md:3: the path tests/old_test.rs"]),
    ("a renamed function", "`walk_rate` sets the speed.", ["page.md:3: the name walk_rate"]),
    ("a nested path", "`../../../src/move.rs`", []),
    ("an external type", "`ThirdParty::DataRecord`", []),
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
        texts = {"guide/page.md": f"# Page\n\n{line}\n"}
        found = reference_errors(texts, SAMPLE_FILES, SAMPLE_SOURCE, {"OUTSIDE_VAR", "ThirdParty::DataRecord"}, lambda path: path.startswith("target/"))
        if len(found) != len(wanted) or not all(any(part in item for item in found) for part in wanted):
            failures.append(f"{title}: {found or 'no error'}")
    for title, diff, wanted in REMOVAL_CASES:
        if removed_names(diff) != wanted:
            failures.append(f"{title}: {removed_names(diff)}, expected {wanted}")
    from tools.wiki_test import check_wiki

    check_wiki()
    if failures:
        fail("build_wiki_bundle selftest failed:\n" + "\n".join(failures))
    print(f"build_wiki_bundle selftest passed: {len(REFERENCE_CASES)} reference cases, {len(REMOVAL_CASES)} removal cases")


def run(args):
    if args == ["selftest"]:
        return selftest()
    if wiki_off():
        if not args:
            # a migration or a hand edit changes a page also while the wiki is off, so the offline copy follows the pages
            try:
                bundle(pages(), refresh=True)
            except (Fail, OSError, UnicodeDecodeError):
                pass  # a wiki that is off passes (D2446), also with a page that the build cannot read
        print(WIKI_OFF)
        return
    if args in (["check"], ["check", "bundle"]):
        warnings = []
        errors = check_errors(warnings=warnings, rules=len(args) == 1)
        for line in warnings:
            print(f"warning: {line}")
        if errors:
            fail("\n".join(errors))
        print("wiki bundle ok")
    elif args == ["links"]:
        errors = structure_errors(pages(), starter=True)
        if errors:
            fail("\n".join(errors))
        print("starter wiki links ok")
    elif not args:
        build()
    elif args == ["open"]:
        build()
        webbrowser.open((WIKI / "index.html").as_uri())
    else:
        fail("usage: python -m tools.build_wiki_bundle [open | links | check [bundle] | selftest]. `check bundle` leaves out the page rules")


if __name__ == "__main__":
    main(run)
