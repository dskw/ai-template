import json
import re
import shutil
import sys
import tempfile
from functools import cache
from pathlib import Path

from tools import build_wiki_bundle
from tools.inherited import History
from tools._lib import (
    DOCS,
    PROJECT_FILE,
    ROOT,
    TEXT_LIMITS,
    any_match,
    fail,
    load_project,
    main,
    read,
    read_table,
    run as shell,
    take_option,
    text_errors,
    tree_files,
    wiki_off,
    wiki_reference_errors,
    write,
)

SCOPE = ["docs/**/*.md", "AGENTS.md", "README.md", "tools/**/*.md", ".agents/skills/**/*.md", ".agents/source/**/*.md", ".agents/cases/**/*.md", "CHANGELOG.md"]
AGNOSTIC = [".agents/skills/**", ".agents/source/agents/**"]
CONTENT = [
    (re.compile(r"\bM\d{3}(?:-P\d{3})?\b"), "a milestone or plan id"),
    (re.compile(r"\b[BN]\d{2}\b"), "a bug or problem id"),
    (re.compile(r"\b\d{4}-\d{2}-\d{2}\b"), "a date"),
    # the version 0.0.0 starts each project, so it is no project content
    (re.compile(r"\b(?!0\.0\.0\b)\d+\.\d+\.\d+\b"), "a version number"),
]
STATE_PATH = re.compile(r"docs/(?:milestones|plans|design)/([^\s`'\")/]+)")
FIXED_NAMES = ("archive", "PROGRESS.md", "PROJECT.md")
WIKI_PAGES = ["docs/wiki/**/*.md"]
WIKI_FREE = ["docs/plans/*/plan.md", "docs/plans/*/implementation.md", "docs/plans/*/extensions.md", "docs/research/*.md", "docs/memories/**/*.md", "docs/design/**/*.md"]
WIKI_LOCATION = ["docs/rulesets/*.md"]
COMMENT_START = re.compile(r"""("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')|#|//|/\*|<!--|--|^\s*\*""")
WIKI_NAME = re.compile(r"docs/wiki(?![\w-])")
FENCE = re.compile(r"^\s*```")
CODE_SPAN = re.compile(r"`[^`]*`")


def exclusions():
    path = DOCS / "rulesets" / "WRITING_RULES.md"
    return [row["Path"] for row in read_table(read(path), "Lint exclusions", ["Path"], "docs/rulesets/WRITING_RULES.md")]


def inherited_style(history, name, item, excluded, baseline):
    if not history.revision or item["Check"] not in ("Project.Blocklist", "Project.SentenceLength") or not any_match(name, SCOPE):
        return False
    first = last = item["Line"]
    lines = read(ROOT / name).split("\n")
    if not 1 <= first <= len(lines):
        return False
    if item["Check"] == "Project.SentenceLength":
        while first > 1 and lines[first - 2].strip():
            first -= 1
        while last < len(lines) and lines[last].strip():
            last += 1
    elif item["Match"] not in lines[first - 1]:
        return False
    old, source = history.position(name, first, last)
    if not old or not any_match(old, SCOPE) or any_match(old, excluded):
        return False
    return any(prior["Line"] == source + item["Line"] - first and all(prior[key] == item[key] for key in ("Check", "Match", "Span"))
               for prior in baseline(old))


def vale_alerts(binary, files, cwd=None):
    """The alerts of Vale per file. Vale matches the globs of its configuration against each path as given, so a relative
    path counts from `cwd`."""
    code, output = shell([binary, "--output=JSON", "--no-exit", "--config", str(ROOT / ".vale.ini"), *files], cwd=cwd)
    try:
        if not code:
            return json.loads(output[output.index("{") :])
    except ValueError:
        pass
    raise ValueError(f"Vale failed:\n{output}")


def vale(files, excluded=(), history=None):
    binary = shutil.which("vale")
    if not binary:
        return ["Vale is not installed, run python -m tools.setup"], []
    errors, warnings = [], []
    history = history or History()

    @cache
    def baseline(old):
        code, text = shell(["git", "--no-replace-objects", "cat-file", "blob", f"{history.revision}:{old}"])
        if code or "\ufffd" in text:
            return []
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / Path(old).name
            write(path, text)
            alerts = vale_alerts(binary, [str(path)])
            return [item for items in alerts.values() for item in items]

    for start in range(0, len(files), 40):
        try:
            for name, items in vale_alerts(binary, files[start : start + 40]).items():
                name = name.replace("\\", "/")
                for item in items:
                    if item["Severity"] == "error" and inherited_style(history, name, item, excluded, baseline):
                        continue
                    line = f"{name}:{item['Line']}: {item['Message']}"
                    (errors if item["Severity"] == "error" else warnings).append(line)
        except ValueError as error:
            return [str(error)], warnings
    return errors, warnings


def content_errors(name, text=None):
    """The project content of a skill or an agent definition. The text of a code block is an example and passes."""
    errors = []
    terms = load_project()["product_terms"] if PROJECT_FILE.exists() else []
    fence = False
    for number, line in enumerate((read(ROOT / name) if text is None else text).split("\n"), 1):
        if FENCE.match(line):
            fence = not fence
        if fence:
            continue
        for pattern, label in CONTENT:
            if pattern.search(line):
                errors.append(f"{name}:{number}: {label}. A skill or an agent definition holds no project content")
        for match in STATE_PATH.finditer(line):
            if match.group() != "docs/milestones/tmp" and match.group(1) not in FIXED_NAMES and not re.search(r"[\[<*]", match.group(1)):
                errors.append(f"{name}:{number}: the path '{match.group(0)}' names a specific file or folder")
        for term in terms:
            if re.search(rf"\b{re.escape(term)}\b", line, re.I):
                errors.append(f"{name}:{number}: the product term '{term}'")
    return errors


def source_files(names):
    if not PROJECT_FILE.exists():
        return []
    found = set()
    for entry in load_project().get("language", []):
        roots = tuple(root.rstrip("/") + "/" for root in entry["source"] + entry["tests"])
        found.update(name for name in names if name.startswith(roots) and name.endswith(tuple(entry["extensions"])))
    return sorted(found)


def wiki_errors(name, text=None, source=False):
    pages_only = any_match(name, WIKI_LOCATION)
    if not source and not pages_only and not any_match(name, WIKI_FREE):
        return []
    try:
        text = read(ROOT / name) if text is None else text
    except UnicodeDecodeError:
        return []
    if not source:
        return wiki_reference_errors(name, text, pages_only)
    return [f"{name}:{number}: a comment names docs/wiki. The wiki is output only: name the code, the design or a rule (D2450)"
            for number, line in enumerate(text.split("\n"), 1) if WIKI_NAME.search(comment(line))]


def comment(line):
    """The comment of a source line: the text from the first comment marker that stands outside a code string."""
    return next((line[match.start():] for match in COMMENT_START.finditer(line) if not match[1]), "")


def lint(files=None, history=None):
    excluded = exclusions()
    names = [name for name in (files if files is not None else tree_files()) if (ROOT / name).is_file()]
    off = wiki_off()
    prose = [name for name in names if any_match(name, SCOPE) and not any_match(name, excluded) and not (off and any_match(name, WIKI_PAGES))
             and (not name.startswith("docs/wiki/") or build_wiki_bundle.article(name.removeprefix("docs/wiki/")))]
    errors, warnings = vale(prose, excluded, history) if prose else ([], [])
    diagrams = {name: read(ROOT / name) for name in prose if not name.startswith("docs/wiki/")}
    errors += build_wiki_bundle.mermaid_errors(diagrams)
    sources = source_files(names)
    for name in names:
        if any_match(name, AGNOSTIC):
            errors += content_errors(name)
        errors += wiki_errors(name, source=name in sources)
    return errors, warnings


TWENTY = "the route menu saves each waypoint of the route in the format of the design and shows a short note"
RECORD_CASES = [
    ("a text change of a fix step", f"- text changed S09-fix old: {TWENTY} new: {TWENTY} 2026-12-01", 0),
    ("a text change of a step", f"- text changed S03 old: {TWENTY} new: {TWENTY} 2026-12-01", 0),
    ("a feature change", f"- feature changed F04 old: {TWENTY} new: {TWENTY} 2026-12-01", 0),
    ("an unblock record", f"- step unblocked S02 old: N01=open N02=open new: user {TWENTY} 2026-12-01", 0),
    ("a security record with many paths", "- security skipped M001-P002 " + " ".join(f"src/net/peer%20link{number}.rs" for number in range(30)) + " 2026-12-01", 0),
    ("a long sentence", f"The tool writes {TWENTY} and then {TWENTY}.", 1),
]
# a records file takes no limit per sentence, so its long sentence passes
RECORDS_FILES = ["problems.md", "extensions.md"]
WIKI_CASES = [
    ("a research file that links to a wiki page", "docs/research/R001-routes.md", "See [the store](../wiki/systems/store.md).", False, 1),
    ("a plan row that links to a wiki page", "docs/plans/M001-P001-routes/plan.md", "| S01 | F01 | Update [the page](../../wiki/README.md) in `docs/wiki/` | TEST a passes | none | deep | I01 |", False, 1),
    ("an implementation row with a wiki path", "docs/plans/M001-P001-routes/implementation.md", "| I01 | docs/wiki/systems/store.md | Describe the store |", False, 1),
    ("a memory that names the wiki", "docs/memories/MEM-store.md", "The page docs/wiki/systems/store.md holds the format.", False, 1),
    ("a design file that names the wiki", "docs/design/STORE.md", "See `docs/wiki/`.", False, 1),
    ("an archived plan", "docs/plans/archive/M001-P001-routes/plan.md", "Update docs/wiki/README.md.", False, 0),
    ("a problems file with a wiki location", "docs/plans/M001-P001-routes/problems.md", "| N01 | plan | 1 | Nit | D2428 | page | docs/wiki/systems/store.md:12 |", False, 0),
    ("a ruleset that names the folder as a location", "docs/rulesets/WIKI_RULES.md", "The optional `docs/wiki/figures.json` declares captures. Serve `docs/wiki`.", False, 0),
    ("a ruleset that names a page in a code block", "docs/rulesets/WRITING_RULES.md", "```\n/docs/wiki/README.md\n```", False, 0),
    ("a ruleset that names a page as a source", "docs/rulesets/PROJECT_RULES.md", "The format is in `docs/wiki/systems/store.md`.", False, 1),
    ("a ruleset that links to a page", "docs/rulesets/PROJECT_RULES.md", "See [the store](../wiki/README.md), in docs/wiki.", False, 1),
    ("a ruleset that links into the wiki folder", "docs/rulesets/PROJECT_RULES.md", "See [the store](../../docs/wiki/systems/).", False, 1),
    ("a code comment that names the wiki", "src/store.py", "x = 1  # see docs/wiki/systems/store.md", True, 1),
    ("a code string that names the capture folder", "src/capture.py", 'TARGET = "docs/wiki/assets/shots"', True, 0),
    ("a code string after an option marker", "src/capture.py", 'parser.add_argument("--out", default="docs/wiki/assets/shots")', True, 0),
    ("a code string with a URL", "src/capture.js", "const page = 'https://example.org/docs/wiki/start';", True, 0),
    ("a comment after a code string", "src/capture.js", 'const page = "https://example.org";  // don\'t copy docs/wiki', True, 1),
    ("a comment line of a block", "src/capture.js", " * The pages of docs/wiki hold the format.", True, 1),
    ("a document outside the named groups", "README.md", "The [developer wiki](docs/wiki/README.md) covers setup.", False, 0),
]
CONTENT_CASES = [
    ("the milestone temporary folder", "Use `docs/milestones/tmp/`.", 0),
    ("a custom milestone folder", "Use `docs/milestones/custom-tmp/`.", 1),
    ("a version number", "Use the version 1.2.3.", 1),
    ("the start version", "Use `0.0.0` unless the user names a version.", 0),
    ("a version in a code block", '```toml\nstart_version = "1.2.3"\n```', 0),
    ("a plan id after a code block", "```\nx\n```\nSee M001.", 1),
]


# the name of --type before the rename under C010
DEPRECATED_TYPE = "--kind"
TEXT_USAGE = f'usage: python -m tools.docs_lint text "<text>" --type <{"|".join(TEXT_LIMITS)}>'


def sample_text(count):
    return " ".join(f"word{number}" for number in range(count))


def text_cases():
    """Per type a text at its upper limit, which passes, and one with one word more, which fails. A text of several
    sentences passes as a sentence when each sentence keeps the limit."""
    cases = []
    for text_type, (_, high) in TEXT_LIMITS.items():
        if text_type == "step":
            continue
        cases.append((f"{text_type} at the limit", text_type, sample_text(high), 0))
        cases.append((f"{text_type} over the limit", text_type, sample_text(high + 1), 1))
    high = TEXT_LIMITS["sentence"][1]
    cases.append(("two sentences at the limit", "sentence", f"{sample_text(high)}. {sample_text(high)}.", 0))
    cases.append(("a step at both limits", "step", f"{sample_text(25)}. {sample_text(15)}.", 0))
    cases.append(("a step over the total limit", "step", f"{sample_text(25)}. {sample_text(16)}.", 1))
    cases.append(("a step with a long sentence", "step", f"Check it! {sample_text(26)}.", 1))
    cases.append(("a step with two lines", "step", "Save\nthen load", 1))
    cases.append(("a non-ASCII step", "step", "Show \u00b1", 1))
    cases.append(("an empty step text", "step", "", 1))
    cases.append(("a step text with a pipe", "step", "Save the route | load it", 1))
    cases.append(("a record of 40 words", "problem-cell", sample_text(40), 0))
    cases.append(("a record of 41 words", "problem-cell", sample_text(41), 1))
    return cases


def text_option(args):
    """The text type of the arguments and whether the deprecated option names it."""
    old = take_option(args, DEPRECATED_TYPE)
    return take_option(args, "--type") or old, old is not None


def check_text(args):
    text_type, deprecated = text_option(args)
    if deprecated:
        print(f"warning: {DEPRECATED_TYPE} is deprecated and leaves with the next version, use --type", file=sys.stderr)
    if text_type not in TEXT_LIMITS or len(args) != 1:
        fail(TEXT_USAGE)
    found = text_errors(args[0], text_type)
    if found:
        fail("\n".join(found))
    print("ok")


def selftest():
    errors = []
    cases = text_cases()
    for title, text_type, text, wanted in cases:
        found = text_errors(text, text_type)
        if len(found) != wanted:
            errors.append(f"{title}: {len(found)} errors, expected {wanted}: {found}")
    for title, args, wanted in (("the type option", ["a", "--type", "topic"], ("topic", False)), ("the deprecated option", ["a", DEPRECATED_TYPE, "topic"], ("topic", True))):
        if text_option(args) != wanted or args != ["a"]:
            errors.append(f"{title}: {args}")
    with tempfile.TemporaryDirectory() as folder:
        for index, (title, line, wanted) in enumerate(RECORD_CASES):
            path = Path(folder) / f"case{index}.md"
            write(path, f"# Case\n\n{line}\n")
            found = vale([str(path)])[0]
            if len(found) != wanted:
                errors.append(f"{title}: {len(found)} errors, expected {wanted}: {found}")
        for name in RECORDS_FILES:
            path = Path(folder) / "records" / name
            write(path, f"# Case\n\nThe tool writes {TWENTY} and then {TWENTY}.\n")
            found = vale([str(path)])[0]
            if found:
                errors.append(f"a long sentence in {name}: {found}")
        binary = shutil.which("vale")
        for name, wanted in (("docs/wiki/page.md", 0), ("docs/wiki/group/page.md", 0), ("docs/wiki/group/part/page.md", 0), ("docs/notes/page.md", 1)):
            write(Path(folder) / name, f"# Case\n\nThe tool writes {TWENTY} and then {TWENTY}.\n")
            alerts = vale_alerts(binary, [name], cwd=folder) if binary else {}
            found = [item for items in alerts.values() for item in items if item["Check"] == "Project.SentenceLength"]
            if len(found) != wanted:
                errors.append(f"a long sentence in {name}: {len(found)} alerts, expected {wanted}")
    for title, text, wanted in CONTENT_CASES:
        found = content_errors(".agents/skills/case/SKILL.md", f"# Case\n\n{text}\n")
        if len(found) != wanted:
            errors.append(f"{title}: {len(found)} errors, expected {wanted}: {found}")
    for title, name, text, source, wanted in WIKI_CASES:
        found = wiki_errors(name, f"# Case\n\n{text}\n", source)
        if len(found) != wanted:
            errors.append(f"{title}: {len(found)} errors, expected {wanted}: {found}")
    rule = next((line for line in read(DOCS / "rulesets" / "ARCHITECTURE_RULES.md").split("\n") if line.startswith("| AR001 |")), "")
    if "`docs/ARCHITECTURE.md`" not in rule or 'wiki = "off"' in rule or wiki_errors("docs/rulesets/ARCHITECTURE_RULES.md", rule):
        errors.append(f"AR001 keeps the decision sentence in docs/ARCHITECTURE.md alone: {rule}")
    if errors:
        fail("docs_lint selftest failed:\n" + "\n".join(errors))
    print(f"docs_lint selftest passed: {len(cases)} text checks, {len(RECORD_CASES) + len(RECORDS_FILES)} record checks, {len(CONTENT_CASES)} content checks, {len(WIKI_CASES) + 1} wiki reference checks")


def run(args):
    if args == ["selftest"]:
        return selftest()
    if args[:1] == ["text"]:
        return check_text(args[1:])
    errors, warnings = lint(args or None)
    for line in warnings:
        print(f"warning: {line}")
    if errors:
        fail("\n".join(errors))
    print("docs ok")


if __name__ == "__main__":
    main(run)
