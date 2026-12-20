import json
import re
import shutil
import tempfile
from functools import cache
from pathlib import Path

from tools import build_wiki_bundle, rule_ids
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
UNITS = (
    r"m/s|km/h|m|cm|mm|km|s|ms|us|ns|Hz|kHz|fps|px|pixels?|degrees?|deg|rad|%|percent|HP|ticks?"
    r"|meters?|seconds?|milliseconds?|minutes?|frames?|bytes?|KB|MB|GB|KiB|MiB|GiB"
)
WIKI_VALUE = re.compile(rf"(?<![\w.])\d+(?:\.\d+)? ?(?:{UNITS})(?![\w/])")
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


def vale_alerts(binary, files):
    code, output = shell([binary, "--output=JSON", "--no-exit", "--config", str(ROOT / ".vale.ini"), *files])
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


def design_rules():
    names = [name for name in rule_ids.rule_files() if name.startswith("docs/design/")]
    return {item for name in names for item, _ in rule_ids.rule_rows(read(ROOT / name))}


def value_warnings(texts, rules):
    warnings = []
    for name, text in texts.items():
        fence = False
        for number, line in enumerate(text.split("\n"), 1):
            if FENCE.match(line):
                fence = not fence
                continue
            if fence or "design/" in line or set(re.findall(rf"\b{rule_ids.RULE_ID}\b", line)) & rules:
                continue
            values = WIKI_VALUE.findall(CODE_SPAN.sub("", line))
            if values:
                listed = ", ".join(values)
                warnings.append(f"{name}:{number}: review {listed}. Link mutable defaults or cite the contract or measurement (D2409)")
    return warnings


def lint(files=None, history=None):
    excluded = exclusions()
    names = [name for name in (files if files is not None else tree_files()) if (ROOT / name).is_file()]
    prose = [name for name in names if any_match(name, SCOPE) and not any_match(name, excluded)
             and (not name.startswith("docs/wiki/") or build_wiki_bundle.article(name.removeprefix("docs/wiki/")))]
    errors, warnings = vale(prose, excluded, history) if prose else ([], [])
    diagrams = {name: read(ROOT / name) for name in prose if not name.startswith("docs/wiki/")}
    errors += build_wiki_bundle.mermaid_errors(diagrams)
    pages = {name: read(ROOT / name) for name in prose if any_match(name, WIKI_PAGES)}
    if pages:
        warnings += value_warnings(pages, design_rules())
    for name in names:
        if any_match(name, AGNOSTIC):
            errors += content_errors(name)
    return errors, warnings


TWENTY = "the route menu saves each waypoint of the route in the format of the design and shows a short note"
RECORD_CASES = [
    ("a text change of a fix step", f"- text changed S09-fix old: {TWENTY} new: {TWENTY} 2026-12-01", 0),
    ("a text change of a step", f"- text changed S03 old: {TWENTY} new: {TWENTY} 2026-12-01", 0),
    ("a feature change", f"- feature changed F04 old: {TWENTY} new: {TWENTY} 2026-12-01", 0),
    ("an unblock record", f"- step unblocked S02 old: N01=open N02=open new: user {TWENTY} 2026-12-01", 0),
    ("a long sentence", f"The tool writes {TWENTY} and then {TWENTY}.", 1),
]
# a records file takes no limit per sentence, so its long sentence passes
RECORDS_FILES = ["problems.md", "extensions.md"]
VALUE_CASES = [
    ("a speed in meters per second", "The walk speed is 6.2 m/s.", 1),
    ("a speed in words", "The walk speed is 6.2 meters per second.", 1),
    ("a time and an angle in a table", "| Turn | 0.2 s | 90 degrees |", 1),
    ("a constant and its file", "`SPEED` in `movement.rs` sets the walk speed.", 0),
    ("a count without a unit", "The gun fires 6 pellets per shot.", 0),
    ("a value in a code span", "Run `tool --wait 5s` once.", 0),
    ("a value in a code block", "```\nspeed = 6.2 m/s\n```", 0),
    ("a design rule with its id", "Rule X101 sets a reach of 3 m.", 0),
    ("a design rule with its file", "The [concept](../../design/CONCEPT.md) sets a reach of 3 m.", 0),
    ("a protocol limit", "The [protocol](../../design/WIRE.md) limits each frame to 32 bytes.", 0),
    ("a copied default", "The default timeout is 10 ms.", 1),
]
CONTENT_CASES = [
    ("the milestone temporary folder", "Use `docs/milestones/tmp/`.", 0),
    ("a custom milestone folder", "Use `docs/milestones/custom-tmp/`.", 1),
    ("a version number", "Use the version 1.2.3.", 1),
    ("the start version", "Use `0.0.0` unless the user names a version.", 0),
    ("a version in a code block", '```toml\nstart_version = "1.2.3"\n```', 0),
    ("a plan id after a code block", "```\nx\n```\nSee M001.", 1),
]


TEXT_USAGE = f'usage: python -m tools.docs_lint text "<text>" --kind <{"|".join(TEXT_LIMITS)}>'


def sample_text(count):
    return " ".join(f"word{number}" for number in range(count))


def text_cases():
    """Per kind a text at its upper limit, which passes, and one with one word more, which fails. A text of several
    sentences passes as a sentence when each sentence keeps the limit."""
    cases = []
    for kind, (_, high) in TEXT_LIMITS.items():
        if kind == "step":
            continue
        cases.append((f"{kind} at the limit", kind, sample_text(high), 0))
        cases.append((f"{kind} over the limit", kind, sample_text(high + 1), 1))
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


def check_text(args):
    kind = take_option(args, "--kind")
    if kind not in TEXT_LIMITS or len(args) != 1:
        fail(TEXT_USAGE)
    found = text_errors(args[0], kind)
    if found:
        fail("\n".join(found))
    print("ok")


def selftest():
    errors = []
    cases = text_cases()
    for title, kind, text, wanted in cases:
        found = text_errors(text, kind)
        if len(found) != wanted:
            errors.append(f"{title}: {len(found)} errors, expected {wanted}: {found}")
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
    for title, text, wanted in CONTENT_CASES:
        found = content_errors(".agents/skills/case/SKILL.md", f"# Case\n\n{text}\n")
        if len(found) != wanted:
            errors.append(f"{title}: {len(found)} errors, expected {wanted}: {found}")
    for title, text, wanted in VALUE_CASES:
        found = value_warnings({"docs/wiki/case.md": f"# Case\n\n{text}\n"}, {"X101"})
        if len(found) != wanted:
            errors.append(f"{title}: {len(found)} warnings, expected {wanted}: {found}")
    if errors:
        fail("docs_lint selftest failed:\n" + "\n".join(errors))
    print(f"docs_lint selftest passed: {len(cases)} text checks, {len(RECORD_CASES) + len(RECORDS_FILES)} record checks, {len(CONTENT_CASES)} content checks, {len(VALUE_CASES)} wiki value checks")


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
