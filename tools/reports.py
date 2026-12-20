import datetime
import html
import json
import math
import os
import re
import tempfile
from pathlib import Path

from tools import agent_report, benchmark, report_metrics
from tools._lib import DOCS, MODEL_TIERS, ROOT, fail, git_ok, main, max_rounds, read, rel
from tools.provider import PROVIDERS
from tools.routing import unique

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


def count(value):
    return type(value) is int and value >= 0


def duration(value):
    return count(value) or (type(value) is float and math.isfinite(value) and value >= 0)


def valid_snapshot(stored):
    if not count(stored["schema"]) or stored["schema"] != 1 or not isinstance(stored["title"], str):
        return False
    try:
        closed = datetime.date.fromisoformat(stored["closed"])
    except (TypeError, ValueError):
        return False
    if closed.isoformat() != stored["closed"]:
        return False
    for key in stored.keys() - {"schema", "id", "title", "closed", "usage", "delivery"}:
        if not count(stored[key]) and not (key == "bugs_fixed" and stored[key] is None):
            return False
    if "delivery" in stored and not valid_delivery(stored):
        return False
    return stored["usage"] is None or valid_usage(stored["usage"])


def valid_usage(usage):
    if not isinstance(usage, dict) or usage.keys() != {"runs", "tokens", "token_runs", "seconds", "timed_runs"}:
        return False
    if not all(count(usage[key]) for key in ("runs", "token_runs", "timed_runs")):
        return False
    if max(usage["token_runs"], usage["timed_runs"]) > usage["runs"]:
        return False
    seconds = usage["seconds"]
    if usage["timed_runs"]:
        if not duration(seconds):
            return False
    elif seconds is not None:
        return False
    return count(usage["tokens"]) if usage["token_runs"] else usage["tokens"] is None


def valid_delivery(stored):
    data = stored["delivery"]
    keys = {
        "timed_steps", "step_seconds", "timed_features", "feature_seconds", "attempted_steps", "first_pass", "retries",
        "interventions", "later_defects", "context_reads", "selected_bytes", "full_bytes", "rounds", "agents",
    }
    if not isinstance(data, dict) or data.keys() != keys:
        return False
    for key in ("timed_steps", "timed_features", "attempted_steps", "context_reads"):
        if not count(data[key]):
            return False
    if max(data["attempted_steps"], data["timed_steps"]) > stored["steps"] or data["timed_features"] > stored["features"]:
        return False
    for key, fields, valid in (
        ("timed_steps", ("step_seconds",), duration), ("timed_features", ("feature_seconds",), duration),
        ("attempted_steps", ("first_pass", "retries"), count), ("context_reads", ("selected_bytes", "full_bytes"), count),
    ):
        for field in fields:
            if not (valid(data[field]) if data[key] else data[field] is None):
                return False
    if data["attempted_steps"] and not 0 <= data["attempted_steps"] - data["first_pass"] <= data["retries"]:
        return False
    if data["context_reads"] and not (data["selected_bytes"] <= data["full_bytes"] and data["full_bytes"] >= data["context_reads"]):
        return False
    if any(data[key] is not None and not count(data[key]) for key in ("interventions", "later_defects")):
        return False
    if not isinstance(data["rounds"], list) or not isinstance(data["agents"], list):
        return False
    rounds = set()
    for row in data["rounds"]:
        if not isinstance(row, dict) or row.keys() != {"scope", "round", "important", "nit"}:
            return False
        if row["scope"] not in ("step", "plan") or not all(count(row[key]) for key in ("round", "important", "nit")):
            return False
        if not 1 <= row["round"] <= max_rounds() or (row["scope"], row["round"]) in rounds:
            return False
        rounds.add((row["scope"], row["round"]))
    roles = agent_report.agents() | {"unknown"}
    agents = set()
    for row in data["agents"]:
        if not isinstance(row, dict) or row.get("provider") not in (*PROVIDERS, "unknown"):
            return False
        # a snapshot from before the model split has the provider and the role alone
        group = tuple(row.get(key) for key in report_metrics.GROUP)
        if not isinstance(row.get("role"), str) or row["role"] not in roles or group in agents:
            return False
        if row.get("tier") not in (None, *MODEL_TIERS) or row.get("usage_gap") not in (None, *agent_report.USAGE_GAPS):
            return False
        if any(row.get(key) is not None and benchmark.label(row[key]) is None for key in ("asked_model", "observed_model")):
            return False
        if not valid_usage({key: value for key, value in row.items() if key not in (*report_metrics.GROUP, "usage_gap")}) or not row["runs"]:
            return False
        agents.add(group)
    return True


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
                stored = json.loads(load(path), object_pairs_hook=unique)
            except (ValueError, RecursionError) as error:
                fail(f"{rel(path)}: invalid snapshot: {error}")
            if (not isinstance(stored, dict) or stored.keys() | {"delivery"} != row.keys()
                    or stored["id"] != key or not valid_snapshot(stored)):
                fail(f"{rel(path)}: expected the snapshot for {key}")
            if closing and closing["id"] == key:
                row["usage"] = stored["usage"] or row["usage"]
                if "delivery" in stored:
                    prior = stored["delivery"]
                    if prior["agents"]:
                        row["delivery"]["agents"] = prior["agents"]
                    if prior["context_reads"]:
                        for field in ("context_reads", "selected_bytes", "full_bytes"):
                            row["delivery"][field] = prior[field]
                    for metric in ("step", "feature"):
                        field = f"timed_{metric}s"
                        if prior[field] > row["delivery"][field]:
                            row["delivery"][field] = prior[field]
                            row["delivery"][f"{metric}_seconds"] = prior[f"{metric}_seconds"]
            elif "delivery" not in stored:
                row = {**stored, "delivery": row["delivery"], "reconstructed": True}
            else:
                row = stored
        if not row.get("reconstructed") and not valid_snapshot(row):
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
    files = {}
    for row in rows:
        path = DATA / (row["id"] + ".json")
        if path.exists() and (not closing or closing["id"] != row["id"]):
            files[path] = load(path)
        else:
            files[path] = json.dumps(row, sort_keys=True, indent=2, allow_nan=False) + "\n"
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
