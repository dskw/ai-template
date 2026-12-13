import datetime
import html
import json
import math
import os
import re
import tempfile
from pathlib import Path

from tools import report_metrics
from tools._lib import DOCS, ROOT, fail, git_ok, main, read, rel

REVIEWS = DOCS / "reviews"
DATA = REVIEWS / "milestone-performance-report"
PAGE = DATA.with_suffix(".html")
TEMPLATE = ROOT / "tools" / "report.html"
USAGE = "usage: python -m tools.reports milestone | one-off TITLE [--text FILE] | selftest"


def checked(path):
    if not path.is_relative_to(ROOT) or ".." in path.parts or path.resolve() != path or path.is_symlink():
        fail(f"unsafe report path: {path}")
    if path.exists() and not path.is_file():
        fail(f"expected a report file: {path}")
    return path


def load(path):
    try:
        return read(checked(path))
    except (OSError, UnicodeError) as error:
        fail(f"cannot read {path}: {error}")


def save(path, text, exclusive=False):
    checked(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    temp = Path(handle.name)
    try:
        with handle:
            handle.write(text.encode("ascii"))
        if exclusive:
            os.link(temp, path)
        else:
            temp.replace(path)
    except FileExistsError:
        fail(f"{rel(path)} already exists")
    finally:
        temp.unlink(missing_ok=True)


def valid_snapshot(stored):
    def count(value):
        return type(value) is int and value >= 0

    if not count(stored["schema"]) or stored["schema"] != 1 or not isinstance(stored["title"], str):
        return False
    try:
        closed = datetime.date.fromisoformat(stored["closed"])
    except (TypeError, ValueError):
        return False
    if closed.isoformat() != stored["closed"]:
        return False
    for key in stored.keys() - {"schema", "id", "title", "closed", "usage"}:
        if not count(stored[key]) and not (key == "bugs_fixed" and stored[key] is None):
            return False
    usage = stored["usage"]
    if usage is None:
        return True
    if not isinstance(usage, dict) or usage.keys() != {"runs", "tokens", "token_runs", "seconds", "timed_runs"}:
        return False
    if not all(count(usage[key]) for key in ("runs", "token_runs", "timed_runs")):
        return False
    if max(usage["token_runs"], usage["timed_runs"]) > usage["runs"]:
        return False
    seconds = usage["seconds"]
    if usage["timed_runs"]:
        if not count(seconds) and not (type(seconds) is float and math.isfinite(seconds) and seconds >= 0):
            return False
    elif seconds is not None:
        return False
    return count(usage["tokens"]) if usage["token_runs"] else usage["tokens"] is None


def snapshots(closing=None):
    if (ROOT / ".git").exists():
        pattern = f":(glob){DATA.relative_to(ROOT).as_posix()}/M[0-9][0-9][0-9].json"
        for options in (["--cached"], []):
            if not git_ok("diff", *options, "--quiet", "--no-renames", "--diff-filter=DMT", "--", pattern):
                fail("restore changed or deleted milestone snapshots before generating reports")
    rows = report_metrics.history()
    if closing:
        rows.append(report_metrics.snapshot(closing))
    found = {}
    for row in rows:
        key = row["id"]
        if not re.fullmatch(r"M[0-9]{3}", key) or key in found:
            fail(f"invalid or duplicate milestone id: {key}")
        path = checked(DATA / f"{key}.json")
        if path.exists():
            try:
                stored = json.loads(load(path))
            except (ValueError, RecursionError) as error:
                fail(f"{rel(path)}: invalid snapshot: {error}")
            if not isinstance(stored, dict) or stored.keys() != row.keys() or stored["id"] != key or not valid_snapshot(stored):
                fail(f"{rel(path)}: expected the snapshot for {key}")
            if closing and closing["id"] == key:
                row["usage"] = stored["usage"] or row["usage"]
            else:
                row = stored
        elif not valid_snapshot(row):
            fail(f"invalid milestone metrics for {key}")
        found[key] = row
    return sorted(found.values(), key=lambda item: (item["closed"], item["id"]))


def escape(text):
    return html.escape(text).encode("ascii", "xmlcharrefreplace").decode("ascii")


def render(title, rows):
    page = load(TEMPLATE)
    if "@@TITLE@@" not in page or page.count("@@DATA@@") != 1:
        fail(f"{rel(TEMPLATE)}: expected @@TITLE@@ and one @@DATA@@")
    data = json.dumps(rows, sort_keys=True, allow_nan=False).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    values = {"@@TITLE@@": escape(title), "@@DATA@@": data}
    return re.sub("@@TITLE@@|@@DATA@@", lambda match: values[match.group()], page)


def milestone_files(closing=None):
    rows = snapshots(closing)
    files = {DATA / (row["id"] + ".json"): json.dumps(row, sort_keys=True, indent=2, allow_nan=False) + "\n" for row in rows}
    index = {"schema": 1, "milestones": [path.name for path in files]}
    files[checked(DATA / "index.json")] = json.dumps(index, indent=2) + "\n"
    files[checked(PAGE)] = render("Milestone performance report", rows)
    return files


def publish(files):
    for path, text in files.items():
        if not path.exists() or load(path) != text:
            save(path, text)
    print(rel(PAGE))


def one_off(title, source=None):
    slug = re.sub("[^A-Za-z0-9]+", "-", title).strip("-")
    if not slug or len(slug) > 100 or any(part in title for part in ("/", "\\", "..")) or not title.isprintable():
        fail("use a short report title without a path")
    path = checked(REVIEWS / f"{datetime.datetime.now():%Y%m%d-%H%M}-{slug}.html")
    if source is None:
        page = render(title, snapshots())
    else:
        text = load(ROOT / source)
        if any(not char.isprintable() and char not in "\t\n" for char in text):
            fail("expected a UTF-8 text file")
        heading = escape(title)
        page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{heading}</title>
<style>
body {{margin: 0 auto; padding: 5vw; max-width: 46rem; color: #173448; background: #f5f8fa; font: 1.1rem/1.6 system-ui}}
main {{border-top: .35rem solid #00796b; overflow-wrap: anywhere}}
pre {{white-space: pre-wrap; font: inherit}}
</style></head>
<body><main><h1>{heading}</h1><pre>{escape(text)}</pre></main></body></html>
"""
    save(path, page, exclusive=True)
    print(rel(path))


def run(args):
    if args == ["selftest"]:
        from tools import report_metrics_test, reports_test

        report_metrics_test.selftest()
        return reports_test.selftest()
    if args == ["milestone"]:
        return publish(milestone_files())
    if args[:1] == ["one-off"] and (len(args) == 2 or (len(args) == 4 and args[2] == "--text")):
        return one_off(args[1], args[3] if len(args) == 4 else None)
    fail(USAGE)


if __name__ == "__main__":
    main(run)
