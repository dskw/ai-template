import argparse
import json
import math
import re
import tempfile
from collections import Counter, defaultdict
from contextlib import redirect_stdout
from decimal import Decimal
from io import StringIO
from pathlib import Path

from tools._lib import Fail, fail, main, milestone_logs, write
from tools.agent_report import RUN_LOG, claude_total, run_usage
from tools.routing import unique

DECIMALS = ("cost_usd", "list_usd", "quota_units", "seconds")


def observe(path, thread=None):
    try:
        with path.open("rb") as handle:
            data = handle.read(16 * 1024**2 + 1)
        if len(data) > 16 * 1024**2:
            fail("Event input exceeds 16 MiB")
        text = data.decode("utf-8")
        if text.lstrip().startswith("["):
            events = json.loads(text, object_pairs_hook=unique)
        else:
            events = [json.loads(line, object_pairs_hook=unique) for line in text.splitlines() if line.strip()]
    except (OSError, ValueError, RecursionError):
        fail("Cannot read Codex JSON array or JSONL notifications")
    if not all(isinstance(event, dict) for event in events):
        fail("Expected JSON objects")
    result = run_usage(events, "codex", thread)
    if thread is None and (result["threads"] or 0) > 1:
        fail("Multiple Codex threads. Select one with --thread ID.")
    if thread is not None and result["usage_source"] is None:
        fail("No cumulative usage for the selected thread")
    return result


def rows(path, max_bytes=None):
    try:
        with path.open("rb") as handle:
            for number, raw in enumerate(iter(lambda: handle.readline(max_bytes + 1 if max_bytes else -1), b""), 1):
                if max_bytes and len(raw) > max_bytes:
                    fail(f"{path}:{number}: row exceeds {max_bytes} bytes")
                line = raw.decode("utf-8")
                if not line.strip():
                    continue
                try:
                    row = json.loads(line, object_pairs_hook=unique)
                except (ValueError, RecursionError):
                    fail(f"{path}:{number}: invalid JSON")
                if not isinstance(row, dict):
                    fail(f"{path}:{number}: expected a JSON object")
                yield number, row
    except (OSError, UnicodeError) as error:
        fail(f"{path}: {error}")


def valid(value, decimal=False):
    if type(value) is int:
        return 0 <= value < 2**63
    return decimal and type(value) is float and math.isfinite(value) and 0 <= value < 2**63


def measure(group, key):
    values = [row[key] for row in group if valid(row.get(key), key in DECIMALS)]
    total = float(sum(Decimal(str(value)) for value in values)) if key in DECIMALS else sum(values)
    return {"sum": total if values else None, "missing": len(group) - len(values)}


def label(value):
    return value if isinstance(value, str) and re.fullmatch(r"[a-zA-Z0-9._:/@+-]{1,128}", value) else None


def mismatches(group, key):
    pairs = []
    for row in group:
        asked = label(row.get("asked_" + key))
        observed = label(row.get("observed_" + key, row.get("model") if key == "model" else None))
        if asked and asked != "inherit" and observed:
            if key == "model" and row.get("provider", "claude") == "claude" and asked in ("haiku", "sonnet", "opus"):
                if re.fullmatch(rf"claude-(?:[0-9]+[.-])*{asked}(?:[.-][0-9]+)*", observed):
                    observed = asked
            pairs.append(asked != observed)
    return {"mismatches": sum(pairs), "compared": len(pairs), "missing": len(group) - len(pairs)}


def report(path):
    groups = defaultdict(list)
    for number, row in rows(path):
        agent = label(row.get("agent"))
        if not agent:
            fail(f"{path}:{number}: missing or invalid agent")
        legacy = "provider" not in row and "invocation" not in row
        provider = "claude" if legacy else label(row.get("provider"))
        if provider == "claude" and row.get("tokens") is None:
            row["tokens"] = claude_total(row)
        profile = None if legacy else label(row.get("profile"))
        binding = label(row.get("profile" if legacy else "binding_profile"))
        groups[provider, profile, binding, agent].append(row)
    result = []
    for (provider, profile, binding, agent), group in groups.items():
        result.append({
            "provider": provider,
            "profile": profile,
            "binding_profile": binding,
            "agent": agent,
            "runs": len(group),
            "statuses": Counter(label(row.get("status")) or "unknown" for row in group),
            "observed_models": Counter(label(row.get("observed_model", row.get("model"))) or "unknown" for row in group),
            "timing_statuses": Counter(label(row.get("timing_status")) or "unknown" for row in group),
            "timing_sources": Counter(label(row.get("timing_source")) or "unknown" for row in group),
            "timing_intervals": Counter(label(row.get("timing_interval")) or "unknown" for row in group),
            "usage_sources": Counter(label(row.get("usage_source")) or "unknown" for row in group),
            "rate_limit_snapshots": sum(bool(row.get("rate_limits")) for row in group),
            "model": mismatches(group, "model"),
            "effort": mismatches(group, "effort"),
            **{key: measure(group, key) for key in ("request_to_record_ms", "intervals", "timed_intervals", "partial_ms",
                                                  "duration_ms", "seconds", "input", "output", "cache_read", "cache_write",
                                                  "reasoning_output", "tokens", "cost_usd", "quota_units")},
        })
    return result


def selftest():
    def save(records):
        write(path, "\n".join(map(json.dumps, records)))

    def command(name, *options):
        with redirect_stdout(StringIO()) as stream:
            try:
                run([name, str(path), *options])
            except Fail:
                return None
        return json.loads(stream.getvalue())

    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "log"
        legacy = {"agent": "implementor", "model": "actual", "profile": "bound", "effort": "high", "seconds": 9}
        current = {"agent": "reviewer", "provider": "codex", "profile": "fast", "asked_model": "one"}
        save([legacy, current, {**current, "observed_model": "two", "duration_ms": 200, "input": 0}])
        old, new = command("report")
        cases = {
            "historical binding": old["provider"] == "claude" and old["profile"] is None and old["binding_profile"] == "bound",
            "model time": old["seconds"]["sum"] == 9 and old["duration_ms"]["sum"] is None,
            "known labels only": new["model"] == {"mismatches": 1, "compared": 1, "missing": 1},
            "zero vs missing": new["input"] == {"sum": 0, "missing": 1} and new["output"]["missing"] == 2,
            "observations": new["observed_models"] == {"unknown": 1, "two": 1} and old["observed_models"] == {"actual": 1},
        }
        counts = dict(legacy, input=20, output=8, cache_read=14, cache_write=0)
        save([counts, dict(counts, cache_read=None), dict(counts, output=False), dict(counts, tokens=50)])
        cases["legacy Claude totals"] = report(path)[0]["tokens"] == {"sum": 92, "missing": 2}
        save([dict(counts, provider="codex"), dict(counts, provider="claude")])
        cases["provider totals"] = [group["tokens"]["sum"] for group in report(path)] == [None, 42]
        account = {"method": "account/rateLimits/updated", "params": {"rateLimits": {
            "primary": {"usedPercent": 0, "windowDurationMins": 300, "resetsAt": 12345},
            "secondary": {"usedPercent": 20.5, "windowDurationMins": 10080, "resetsAt": None},
            "credits": {"balance": "private"}}}}

        def update(identity, total):
            return {"method": "thread/tokenUsage/updated", "params": {"threadId": identity, "turnId": "private",
                    "tokenUsage": {"total": total, "last": {"totalTokens": 1}}}}

        one = update("private-a", {"totalTokens": 10})
        two = update("private-a", {"totalTokens": 15, "inputTokens": 9, "cachedInputTokens": 3,
                                   "outputTokens": 6, "reasoningOutputTokens": 4})
        events = [one, two, two, account, {"method": "item/completed", "params": {"text": "private"}}]
        write(path, json.dumps(events, indent=2))
        observed = command("observe")
        cases["account privacy"] = "private" not in json.dumps(observed) and observed["cost_usd"] is observed["quota_units"] is None
        cases["account windows"] = (observed["rate_limits_source"] == "app_server" and
                                    observed["rate_limits"]["primary"] == {"used_percent": 0, "window_minutes": 300, "resets_at": 12345} and
                                    observed["rate_limits"]["secondary"]["used_percent"] == 20.5)
        cases["cumulative"] = [observed[key] for key in ("tokens", "input", "cache_read", "output", "reasoning_output")] == [15, 6, 3, 6, 4]
        save([*events, update("private-b", {"totalTokens": 3})])
        cases["thread isolation"] = (command("observe") is None and command("observe", "--thread", "absent") is None and
                                     command("observe", "--thread", "private-a")["tokens"] == 15 and
                                     observe(path, "private-b")["input"] is None)
        save([update("a", {"inputTokens": False, "cachedInputTokens": -1, "outputTokens": 0})])
        invalid = observe(path)
        cases["invalid counters"] = invalid["tokens"] is invalid["cache_read"] is invalid["input"] is None and invalid["output"] == 0
        write(path, "[{}")
        cases["broken events"] = command("observe") is None
        save([{**current, **observed, "status": "stopped"}])
        grouped = report(path)[0]
        cases["summary"] = (grouped["statuses"] == {"stopped": 1} and grouped["rate_limit_snapshots"] == 1 and
                            grouped["usage_sources"] == {"app_server": 1} and grouped["tokens"] == {"sum": 15, "missing": 0})
        alias = {**legacy, "asked_model": "haiku", "model": "claude-haiku-4-5-20251001"}
        save([alias, {**alias, "asked_model": "claude-haiku-3-5"}])
        cases["family vs version"] = report(path)[0]["model"] == {"mismatches": 1, "compared": 2, "missing": 0}
    errors = [name for name, result in cases.items() if not result]
    if errors:
        fail(f"benchmark selftest failed: {', '.join(errors)}")
    print(f"benchmark selftest passed: {len(cases)} checks")


def run(args):
    parser = argparse.ArgumentParser(prog="python -m tools.benchmark")
    actions = parser.add_subparsers(dest="action", required=True)
    summary = actions.add_parser("report", help="Summarize local agent usage")
    summary.add_argument("path", nargs="?", type=Path, help="Agent log (defaults to the current milestone log)")
    events = actions.add_parser("observe", help="Read Codex usage from local JSON or JSONL notifications")
    events.add_argument("path", type=Path)
    events.add_argument("--thread", help="Select one thread in a multi-thread log")
    actions.add_parser("selftest", help="Run offline checks")
    options = parser.parse_args(args)
    if options.action == "selftest":
        return selftest()
    if options.action == "report":
        path = options.path or milestone_logs() / RUN_LOG
        result = [] if options.path is None and not path.exists() else report(path)
    else:
        result = observe(options.path, options.thread)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main(run)
