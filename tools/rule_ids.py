import re
from pathlib import PurePosixPath

from tools._lib import ROOT, any_match, fail, main, split_row, tree_files

RULE_FILES = ["docs/rulesets/*.md", "docs/design/**/*.md"]
RULE_ID = r"[A-Z]+-?\d+[a-z]?"
ID_PARTS = re.compile(r"^([A-Z]+)-?(\d+)([a-z]?)$")
ID_LIST = rf"{RULE_ID}(?:(?:, and |, | and | to ){RULE_ID})*"
RANGE_SENTENCE = re.compile(rf"\b[Rr]ules? ({ID_LIST}) (?:is|are) in [^`.]*`([^`]+)`")


def id_key(item):
    prefix, number, suffix = ID_PARTS.match(item).groups()
    return prefix, int(number), suffix


def rule_definitions(text):
    lines = text.split("\n")
    in_table = False
    for number, line in enumerate(lines, 1):
        if not line.startswith("|"):
            in_table = False
            continue
        cells = split_row(line)
        if cells == ["ID", "Rule"]:
            in_table = True
        elif in_table and cells and re.fullmatch(RULE_ID, cells[0]):
            yield cells[0], number, cells[1:]


def rule_rows(text):
    return [(item, number) for item, number, _ in rule_definitions(text)]


def named_ids(listing, held):
    named = set()
    for item in re.split(r", and |, | and ", listing):
        first, _, last = item.partition(" to ")
        if not last:
            named.add(first)
            continue
        low, high = id_key(first), id_key(last)
        named.update(rule for rule in held if low <= id_key(rule) <= high)
        named.update((first, last))
    return named


def target_of(source, path, texts, on_disk=True):
    for candidate in (path, str(PurePosixPath(source).parent / path)):
        parts = []
        for part in candidate.split("/"):
            if part == "..":
                parts = parts[:-1]
            elif part not in ("", "."):
                parts.append(part)
        name = "/".join(parts)
        if name in texts or (on_disk and (ROOT / name).is_file()):
            return name
    return None


def definitions(texts):
    found = []
    first_use = {}
    held = {}
    rules = {}
    for name in sorted(texts):
        held[name] = set()
        for item, number, cells in rule_definitions(texts[name]):
            held[name].add(item)
            if item in first_use:
                found.append(f"{name}:{number}: the rule id {item} is in use at {first_use[item]}")
            else:
                first_use[item] = f"{name}:{number}"
                rules[item] = cells
    return rules, held, found


def errors(texts):
    _, held, found = definitions(texts)
    groups = {}
    for name in sorted(texts):
        for number, line in enumerate(texts[name].split("\n"), 1):
            if line.startswith("|"):
                continue
            for match in RANGE_SENTENCE.finditer(line):
                target = target_of(name, match.group(2), texts)
                if target is None:
                    found.append(f"{name}:{number}: the range sentence names the missing file {match.group(2)}")
                    continue
                if target not in held:
                    held[target] = {item for item, _ in rule_rows((ROOT / target).read_text(encoding="utf-8"))}
                for item in named_ids(match.group(1), held[target]):
                    prefix = id_key(item)[0]
                    group = groups.setdefault((name, target, prefix), {"lines": [], "named": set()})
                    group["named"].add(item)
                    if number not in group["lines"]:
                        group["lines"].append(number)
    for (name, target, prefix), group in groups.items():
        rules = {item for item in held[target] if id_key(item)[0] == prefix}
        lines = ", ".join(str(number) for number in group["lines"])
        missing = sorted(rules - group["named"], key=id_key)
        stale = sorted(group["named"] - rules, key=id_key)
        if missing:
            found.append(f"{name}:{lines}: the range sentences of {target} leave out the rules {', '.join(missing)}")
        if stale:
            found.append(f"{name}:{lines}: the range sentences of {target} name the rules {', '.join(stale)}, which it does not hold")
    return found


RULESETS = "docs/rulesets/*.md"
# the project writes this file, so its text follows no table rule
PROJECT_RULES = "docs/rulesets/PROJECT_RULES.md"
STEP = re.compile(r"\d+\. ")


def prose_errors(texts):
    """Each line of a ruleset file that states a rule outside a table. A heading, a table row, a code block and a
    range sentence pass. A numbered step passes: its number names it."""
    found = []
    for name in sorted(texts):
        if not any_match(name, [RULESETS]) or name == PROJECT_RULES:
            continue
        fenced = 0
        for number, line in enumerate(texts[name].split("\n"), 1):
            ticks = len(line) - len(line.lstrip("`"))
            if ticks >= 3 and (not fenced or (ticks >= fenced and not line.strip("`"))):
                fenced = 0 if fenced else ticks
            elif not fenced and line.strip() and not line.startswith(("#", "|")) and not STEP.match(line) and not RANGE_SENTENCE.search(line):
                found.append(f"{name}:{number}: a ruleset file states each rule in a table row with an id")
    return found


def rule_files():
    return [name for name in tree_files() if any_match(name, RULE_FILES)]


def check_errors(prose=True):
    """The errors of the rule files. `prose` adds the lines outside a table, which only the template refuses."""
    texts = {name: (ROOT / name).read_text(encoding="utf-8") for name in rule_files()}
    return errors(texts) + (prose_errors(texts) if prose else [])


SAMPLE_CONVENTIONS = """# Sample conventions

## Rules
| ID | Rule |
|---|---|
| X001 | One. |
| X002 | Two. |

Rules X010 to X012 and X014 are in `docs/design/SAMPLE.md`. Rule X013 is in `docs/design/SAMPLE.md`.
"""

SAMPLE_DESIGN = """# Sample design

## Rules
| ID | Rule |
|---|---|
| X010 | Ten. |
| X011 | Eleven. |
| X011a | Eleven a. |
| X012 | Twelve. |
| X013 | Thirteen. |
| X014 | Fourteen. |

## Decisions
| ID | Decision |
|---|---|
| X001 | A decision table reuses a prefix. |
"""

SELFTEST_CASES = [
    ("clean files", {}, []),
    ("a duplicate rule id", {"docs/design/SAMPLE.md": SAMPLE_DESIGN + "\n## More rules\n| ID | Rule |\n|---|---|\n| X012 | Again. |\n"}, ["the rule id X012 is in use"]),
    ("a new rule outside the range", {"docs/design/SAMPLE.md": SAMPLE_DESIGN + "\n| ID | Rule |\n|---|---|\n| X015 | Fifteen. |\n"}, ["leave out the rules X015"]),
    ("a list form", {"docs/SAMPLE_CONVENTIONS.md": SAMPLE_CONVENTIONS.replace("X010 to X012 and X014", "X010, X011, X011a and X012")}, ["leave out the rules X014"]),
    ("a rule that moved away", {"docs/design/SAMPLE.md": SAMPLE_DESIGN.replace("| X013 | Thirteen. |\n", "")}, ["name the rules X013"]),
]


def selftest():
    failures = []
    for title, change, wanted in SELFTEST_CASES:
        texts = {"docs/SAMPLE_CONVENTIONS.md": SAMPLE_CONVENTIONS, "docs/design/SAMPLE.md": SAMPLE_DESIGN}
        texts.update(change)
        found = errors(texts)
        if len(found) != len(wanted) or not all(any(part in line for line in found) for part in wanted):
            failures.append(f"{title}: {found or 'no error'}")
    ruleset = "# Sample\n\n## Rules\n| ID | Rule |\n|---|---|\n| X001 | One. |\n\n```\nA sample line.\n```\n1. Read the sample.\nRules X010 to X012 are in `docs/design/SAMPLE.md`.\n"
    prose = prose_errors({"docs/rulesets/SAMPLE_RULES.md": ruleset + "Write no rule here.\n", PROJECT_RULES: "Free text.\n", "docs/design/SAMPLE.md": "Free text.\n"})
    if prose_errors({"docs/rulesets/SAMPLE_RULES.md": ruleset}) or prose != ["docs/rulesets/SAMPLE_RULES.md:13: a ruleset file states each rule in a table row with an id"]:
        failures.append(f"a rule sentence outside a table: {prose}")
    nested = ruleset + "````\n```\nA nested line.\n```\n````\n"
    if prose_errors({"docs/rulesets/SAMPLE_RULES.md": nested}):
        failures.append("a nested code block counts as prose")
    if failures:
        fail("rule_ids selftest failed:\n" + "\n".join(failures))
    print(f"rule_ids selftest passed: {len(SELFTEST_CASES) + 1} cases")


def run(args):
    if args == ["selftest"]:
        return selftest()
    if args:
        fail("usage: python -m tools.rule_ids [selftest]")
    found = check_errors()
    if found:
        fail("\n".join(found))
    print("rule ids ok")


if __name__ == "__main__":
    main(run)
