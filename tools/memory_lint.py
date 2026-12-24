import re
from datetime import datetime, timedelta

import yaml

from tools import memory_index
from tools._lib import ROOT, Fail, fail, main, milestones, plans, read, words

BLOCKLIST = ROOT / "tools" / "vale" / "styles" / "Project" / "Blocklist.yml"
TYPES = ("user", "feedback", "project", "reference", "permission")
# a date, or a date with a time; YAML turns a time with seconds into a timestamp, which reads back with seconds
MOMENT = re.compile(r"^\d{4}-\d{2}-\d{2}(?: \d{2}:\d{2}(?::\d{2})?)?$")
DURATION = re.compile(r"^(\d+)(min|h|d)$")
UNITS = {"min": "minutes", "h": "hours", "d": "days"}
SCOPE = re.compile(r"^(milestone|plan)((?: \S+)+)$")
FORMS = "a duration such as 5min, 2h or 1d, a date, a date with a time, 'milestone <id> [<id> ...]' or 'plan <id> [<id> ...]'"


def stale_date(all_plans):
    closed = sorted((plan["meta"]["closed"] for plan in all_plans if plan["archived"]), reverse=True)
    return closed[4] if len(closed) >= 5 else None


def moment(text):
    """The point in time of a date or a date with a time, or None."""
    if not MOMENT.match(text):
        return None
    for form in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, form)
        except ValueError:
            continue
    return None


def validity(meta, now, closed):
    """The error of the field `valid-until` and whether the memory is past its end. `closed` maps each milestone id
    and each plan id to whether it closed. A duration counts from `modified`, a date holds to the end of its day, and
    a list of ids ends when the last of them closes."""
    value = meta.get("valid-until", "")
    if not value:
        return ("a permission needs valid-until: a time, a plan or a milestone ends it" if meta.get("type") == "permission" else None), False
    duration = DURATION.match(value)
    if duration:
        start = meta.get("modified", "")
        if len(start) <= 10 or moment(start) is None:
            return "valid-until: a duration counts from modified, which needs a date and a time", False
        return None, now >= moment(start) + timedelta(**{UNITS[duration.group(2)]: int(duration.group(1))})
    if MOMENT.match(value):
        end = moment(value)
        if end is None:
            return f"valid-until: {value} is no valid date", False
        return None, now >= (end + timedelta(days=1) if len(value) == 10 else end)
    scope = SCOPE.match(value)
    if not scope:
        return f"valid-until must be {FORMS}", False
    scope_type, ids = scope.group(1), scope.group(2).split()
    unknown = [item for item in ids if (scope_type, item) not in closed]
    if unknown:
        return f"valid-until names the unknown {scope_type} {' '.join(unknown)}", False
    return None, all(closed[(scope_type, item)] for item in ids)


def closed_ids(all_plans):
    """Whether each milestone and each plan closed, by its type and its id."""
    found = {("milestone", item["id"]): item["meta"]["status"] == "closed" for item in milestones()}
    found.update({("plan", plan["id"]): plan["meta"]["status"] == "closed" for plan in all_plans})
    return found


def readers_error(meta):
    """The error of the field `readers`, or None."""
    names = memory_index.readers(meta)
    unknown = [name for name in names if name not in memory_index.READERS]
    if unknown:
        return f"readers must name {', '.join(memory_index.READERS)}, not {' '.join(unknown)}"
    if "all" in names and len(names) > 1:
        return "readers 'all' stands alone"
    if len(set(names)) != len(names):
        return "readers names a reader twice"
    return None


def lint():
    errors, stale = [], []
    for path in memory_index.ENTRIES.glob("*"):
        if path.name != ".gitkeep" and not memory_index.ENTRY_FILE.match(path.name):
            errors.append(f"docs/memories/{path.name}: the file name must have the form MEM-[NAME].md")
    if errors:
        return errors, stale
    try:
        entries = memory_index.entries()
        all_plans = plans()
        limit = stale_date(all_plans)
        closed = closed_ids(all_plans) if any(entry["meta"].get("valid-until") for entry in entries) else {}
    except Fail as error:
        return [str(error)], stale
    blocked = [token.lower() for token in yaml.safe_load(read(BLOCKLIST))["tokens"]]
    now = datetime.now()
    for entry in entries:
        name, meta = entry["rel"], entry["meta"]
        if meta.get("type") not in TYPES:
            errors.append(f"{name}: type must be one of {', '.join(TYPES)}")
        error = readers_error(meta)
        if error:
            errors.append(f"{name}: {error}")
        if meta.get("inject", "full") != "full":
            errors.append(f"{name}: inject must be 'full'")
        if meta.get("source") != "user" and not re.fullmatch(r"M\d{3}-P\d{3}", meta.get("source", "")):
            errors.append(f"{name}: source must be a plan id or 'user'")
        if moment(meta.get("modified", "")) is None:
            errors.append(f"{name}: modified must be a date or a date with a time")
        elif limit and meta["modified"][:10] < limit:
            stale.append(f"{name}: stale, modified {meta['modified']} is before {limit}")
        error, ended = validity(meta, now, closed)
        if error:
            errors.append(f"{name}: {error}")
        elif ended:
            stale.append(f"{name}: past its end, valid until {meta['valid-until']}; memory-consolidate deletes it")
        if words(entry["title"]) > 12:
            errors.append(f"{name}: the title is the index summary, max 12 words")
        if len([line for line in entry["body"] if line.strip()]) > 15:
            errors.append(f"{name}: max 15 body lines")
        text = read(ROOT / name)
        if not text.isascii():
            errors.append(f"{name}: ASCII only")
        errors += [f"{name}: '{token}' is on the blocklist" for token in blocked if token in text.lower()]
    if sum(entry["meta"].get("inject") == "full" for entry in entries) > memory_index.INJECT_LIMIT:
        errors.append(f"docs/memories: max {memory_index.INJECT_LIMIT} entries with inject: full, the session start shows their bodies")
    if len(entries) > 100:
        errors.append("docs/MEMORY.md: max 100 lines, run memory-consolidate")
    index = read(memory_index.INDEX) if memory_index.INDEX.exists() else ""
    if index != memory_index.index_text():
        errors.append("docs/MEMORY.md is stale, run python -m tools.memory_index")
    return errors, stale


def errors(strict=False):
    found, stale = lint()
    return found + stale if strict else found


NOW = datetime(2026, 11, 10, 12, 0)
CLOSED = {("milestone", "M001"): True, ("milestone", "M002"): False, ("plan", "M001-P001"): True, ("plan", "M002-P001"): False}
# the title, the fields, whether the lint refuses the field and whether the memory is past its end
VALIDITY_CASES = [
    ("no end", {"modified": "2026-11-10"}, False, False),
    ("minutes before the end", {"modified": "2026-11-10 11:56", "valid-until": "5min"}, False, False),
    ("minutes past the end", {"modified": "2026-11-10 11:55", "valid-until": "5min"}, False, True),
    ("hours before the end", {"modified": "2026-11-10 10:30", "valid-until": "2h"}, False, False),
    ("hours past the end", {"modified": "2026-11-10 09:00", "valid-until": "2h"}, False, True),
    ("days before the end", {"modified": "2026-11-09 13:00", "valid-until": "1d"}, False, False),
    ("days past the end", {"modified": "2026-11-09 11:00", "valid-until": "1d"}, False, True),
    ("a duration without a time", {"modified": "2026-11-10", "valid-until": "2h"}, True, False),
    ("a date before its end", {"modified": "2026-11-01", "valid-until": "2026-11-10"}, False, False),
    ("a date past its end", {"modified": "2026-11-01", "valid-until": "2026-11-09"}, False, True),
    ("a date with a time before its end", {"modified": "2026-11-01", "valid-until": "2026-11-10 12:30"}, False, False),
    ("a date with a time past its end", {"modified": "2026-11-01", "valid-until": "2026-11-10 11:30"}, False, True),
    ("a date that does not exist", {"modified": "2026-11-01", "valid-until": "2026-13-01"}, True, False),
    ("an open milestone", {"modified": "2026-11-01", "valid-until": "milestone M002"}, False, False),
    ("closed milestones", {"modified": "2026-11-01", "valid-until": "milestone M001"}, False, True),
    ("a closed and an open plan", {"modified": "2026-11-01", "valid-until": "plan M001-P001 M002-P001"}, False, False),
    ("a closed plan", {"modified": "2026-11-01", "valid-until": "plan M001-P001"}, False, True),
    ("an unknown milestone", {"modified": "2026-11-01", "valid-until": "milestone M009"}, True, False),
    ("an unknown plan", {"modified": "2026-11-01", "valid-until": "plan M001-P009"}, True, False),
    ("a plan id as a milestone", {"modified": "2026-11-01", "valid-until": "milestone M001-P001"}, True, False),
    ("an unknown form", {"modified": "2026-11-01", "valid-until": "next week"}, True, False),
    ("a permission without an end", {"type": "permission", "modified": "2026-11-01"}, True, False),
    ("a permission with an end", {"type": "permission", "modified": "2026-11-01", "valid-until": "milestone M002"}, False, False),
    ("a unit without a number", {"modified": "2026-11-01 10:00", "valid-until": "h"}, True, False),
]


# the title, the fields, whether the lint refuses the field and the readers of the index line
READER_CASES = [
    ("no field", {}, False, "[main]"),
    ("one reader", {"readers": "implementor"}, False, "[implementor]"),
    ("two readers", {"readers": "implementor reviewer"}, False, "[implementor reviewer]"),
    ("a list", {"readers": ["main", "researcher"]}, False, "[main researcher]"),
    ("all", {"readers": "all"}, False, "[all]"),
    ("an unknown reader", {"readers": "modeler"}, True, None),
    ("all beside a reader", {"readers": "all main"}, True, None),
    ("a reader twice", {"readers": "main main"}, True, None),
]


def selftest():
    found = []
    for title, meta, refused, shown in READER_CASES:
        error = readers_error(meta)
        line = memory_index.index_line({"meta": {"type": "feedback", **meta}, "name": "MEM-sample", "title": "Sample"})
        if bool(error) != refused or (shown and f"[feedback] {shown} MEM-sample: Sample" not in line):
            found.append(f"readers, {title}: error {error!r} and index line {line.strip()!r}")
    for title, meta, refused, ended in VALIDITY_CASES:
        error, past = validity(meta, NOW, CLOSED)
        if bool(error) != refused or past != ended:
            found.append(f"{title}: error {error!r} and past {past}, expected a refusal {refused} and past {ended}")
    if found:
        fail("memory_lint selftest failed:\n" + "\n".join(found))
    print(f"memory_lint selftest passed: {len(VALIDITY_CASES)} checks of valid-until, {len(READER_CASES)} checks of readers")


def run(args):
    if args == ["selftest"]:
        return selftest()
    if args not in ([], ["--strict"]):
        fail("usage: python -m tools.memory_lint [--strict] | selftest")
    found, stale = lint()
    for line in stale:
        print(f"warning: {line}")
    if found or (stale and args):
        fail("\n".join(found + (stale if args else [])))
    print("memory ok")


if __name__ == "__main__":
    main(run)
