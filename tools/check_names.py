import re
from pathlib import PurePosixPath

from tools._lib import GENERATED, ROOT, any_match, fail, format_row, main, read, read_table, tree_files, write
from tools.inherited import History

WORDS = {"kind": "type", "kinds": "types"}
RULES = "docs/rulesets/CODE_RULES.md"
PROJECT = "docs/rulesets/PROJECT_RULES.md"
TABLE = "Foreign names"
BASELINE = "docs/RENAMES.md"
HEADER = ["Path", "Name", "Count", "Owner", "Proposal"]
# the provider outputs repeat their source, and only a tool writes a record of a milestone or of a plan
SKIPPED = GENERATED + ["CLAUDE.md", "docs/milestones/**", "docs/plans/**", "docs/reviews/**", BASELINE]
TOKEN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
PART = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+")
PROSE = (".md", ".txt")
HEAD = f"""# Open renames

The names that still hold the word of C010 in `{RULES}`. The name check reports them as warnings until their rename.
Print each line with `python -m tools.check_names list`.

## Hits
{format_row(HEADER)}
{"|" + "---|" * len(HEADER)}
"""
USAGE = "usage: python -m tools.check_names [FILE ...] | list | prune | selftest"


def cased(part):
    new = WORDS[part.lower()]
    return new.upper() if part.isupper() else new.capitalize() if part[0].isupper() else new


def proposal(token, path):
    new = PART.sub(lambda match: cased(match[0]) if match[0].lower() in WORDS else match[0], token)
    file = PurePosixPath(path)
    if new.strip("_").lower() not in WORDS.values() or file.suffix in PROSE:
        return new
    new = new.strip("_")
    stem = re.sub(r"[^A-Za-z0-9]+", "_", file.stem).strip("_").removesuffix("_test") or "item"
    if new.isupper():
        return f"{stem.upper()}_{new}"
    if new[0].isupper():
        return "".join(part.capitalize() for part in stem.split("_")) + new
    return f"{stem.lower()}_{new}"


def hits(text):
    found = []
    for number, line in enumerate(text.split("\n"), 1):
        for token in TOKEN.findall(line):
            if any(part.lower() in WORDS for part in PART.findall(token)):
                found.append((number, token))
    return found


def foreign(root=ROOT):
    """The foreign names as (path glob, name): the rows of the setup, then the rows of the project. The project file can
    hold each name that its own rows list."""
    found = []
    for name in (RULES, PROJECT):
        path = root / name
        text = read(path) if path.is_file() else ""
        if name == PROJECT and f"## {TABLE}" not in text.split("\n"):
            continue
        rows = [(row["Path"], row["Name"].strip("`")) for row in read_table(text, TABLE, ["Path", "Name", "Owner"], name)]
        found += rows + ([(PROJECT, mark) for _, mark in rows if mark != "*"] if name == PROJECT else [])
    return found


def baseline(root=ROOT):
    path = root / BASELINE
    if not path.is_file():
        return {}
    rows = read_table(read(path), "Hits", HEADER, BASELINE)
    for row in rows:
        if not row["Count"].isdigit():
            fail(f"{BASELINE}: the count of {row['Path']} must be a number")
    return {(row["Path"], row["Name"].strip("`")): row for row in rows}


def skipped(name, allowed):
    return any_match(name, SKIPPED) or any(mark == "*" and any_match(name, [pattern]) for pattern, mark in allowed)


def file_hits(name, allowed, history=None):
    if skipped(name, allowed):
        return {}
    data = (ROOT / name).read_bytes()
    if 0 in data[:8192]:
        return {}
    try:
        return text_hits(name, data.decode("utf-8"), allowed, history)
    except UnicodeDecodeError:
        return {}


def text_hits(name, text, allowed, history=None):
    """The lines of each name of a text that holds the word, without the foreign names and the lines of C017."""
    if skipped(name, allowed):
        return {}
    marks = {mark for pattern, mark in allowed if any_match(name, [pattern])}
    found = {}
    for number, token in hits(text):
        if token not in marks and not (history and history.origin(name, number)):
            found.setdefault(token, []).append(number)
    return found


def judge(name, found, base):
    """The error lines and the open lines of one file as (line, token), by the counts of the baseline."""
    errors, opened = [], []
    for token, lines in found.items():
        row = base.get((name, token))
        limit = int(row["Count"]) if row else 0
        if len(lines) <= limit:
            opened += [(number, token) for number in lines]
            continue
        note = f", the baseline holds {limit} of {len(lines)}" if limit else ""
        errors += [f"{name}:{number}: the name {token} holds the word of C010, use for example {proposal(token, name)}{note}" for number in lines]
    return errors, opened


def check(files=None, history=None):
    allowed, base = foreign(), baseline()
    history = history or History()
    errors, count, done = [], 0, 0
    names = [name for name in (files if files is not None else tree_files()) if (ROOT / name).is_file()]
    for name in names:
        found = file_hits(name, allowed, history)
        failed, opened = judge(name, found, base)
        errors += failed
        count += len(opened)
        done += sum(1 for (path, token), row in base.items() if path == name and len(found.get(token, [])) < int(row["Count"]))
    done += sum(1 for path, _ in base if files is None and path not in names)
    warnings = []
    if count:
        warnings.append(f"{count} open renames of C010 from {BASELINE}, print them with python -m tools.check_names list")
    if done:
        warnings.append(f"{BASELINE} holds {done} rows with finished renames, run python -m tools.check_names prune")
    return errors, warnings


def open_lines():
    allowed, base = foreign(), baseline()
    lines = []
    for name in sorted({path for path, _ in base}):
        if not (ROOT / name).is_file():
            continue
        for number, token in sorted(judge(name, file_hits(name, allowed), base)[1]):
            row = base[(name, token)]
            lines.append(f"{name}:{number}: {token} -> {row['Proposal'].strip('`')} ({row['Owner']})")
    return lines


def prune():
    allowed, base = foreign(), baseline()
    if not base:
        return 0
    kept, dropped = [], 0
    for (name, token), row in base.items():
        found = len(file_hits(name, allowed).get(token, [])) if (ROOT / name).is_file() else 0
        count = min(found, int(row["Count"]))
        dropped += count < int(row["Count"])
        if count:
            kept.append(format_row([row["Path"], row["Name"], str(count), row["Owner"], row["Proposal"]]))
    write(ROOT / BASELINE, HEAD + "".join(line + "\n" for line in kept))
    return dropped


def run(args):
    if args == ["selftest"]:
        from tools.check_names_test import selftest

        return selftest()
    if args == ["list"]:
        print("\n".join(open_lines()) or "no open rename")
        return
    if args == ["prune"]:
        print(f"{BASELINE}: {prune()} rows changed")
        return
    if any(name.startswith("-") for name in args):
        fail(USAGE)
    errors, warnings = check(args or None)
    for line in warnings:
        print(f"warning: {line}")
    if errors:
        fail("\n".join(errors))
    print("names ok")


if __name__ == "__main__":
    main(run)
