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

from tools._lib import ROOT, Fail, fail, main, milestone_logs, read, read_table, write
from tools.agent_report import RUN_LOG, claude_total, run_usage
from tools.provider import PROVIDERS
from tools.routing import LIMITS, PROFILES, unique

USAGE = ("usage: python -m tools.benchmark report [PATH] | observe FILE [--thread ID] | cases | "
         "template CHECKOUT PROVIDER PROFILE [STRATEGY] [--billing metered|subscription] [--goal GOAL] | "
         "validate FILE | compare A B | gate A B | recommend A B | project A B [A2 B2 ...] | selftest")
RESOURCES = ("elapsed_ms", "tokens", "premium_tokens", "cost_usd")
MEASURES = ("retries", "escaped_defects", *RESOURCES, "quota_units")
SETTINGS = ("profile", "model", "strategy")
PROJECT_SETTINGS = ("model", "workers", "strategy")
PROJECT_CONTROLS = ("provider", "profile", "billing", "controls", "effort")
BILLING = ("metered", "subscription")
PRIMARY = {
    "speed": ("elapsed_ms",),
    "economy": ("tokens", "premium_tokens", "quota_units"),
    "quality": ("retries",),
    "balanced": (*RESOURCES, "quota_units"),
}
DECIMALS = ("cost_usd", "list_usd", "quota_units", "seconds")
WINDOWS = ("seven_day", "five_hour")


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


def rows(path, trial=False):
    try:
        with path.open("rb") as handle:
            for number, raw in enumerate(iter(lambda: handle.readline(65537 if trial else -1), b""), 1):
                if trial and len(raw) > 65536:
                    fail(f"{path}:{number}: trial row exceeds 64 KiB")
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
            "usage_sources": Counter(label(row.get("usage_source")) or "unknown" for row in group),
            "rate_limit_snapshots": sum(bool(row.get("rate_limits")) for row in group),
            "model": mismatches(group, "model"),
            "effort": mismatches(group, "effort"),
            **{key: measure(group, key) for key in ("duration_ms", "seconds", "input", "output", "cache_read", "cache_write",
                                                  "reasoning_output", "tokens", "cost_usd", "quota_units")},
        })
    return result


def catalog():
    path = ROOT / "tools/BENCHMARK.md"
    try:
        table = read_table(read(path), "Tasks", ["ID", "Task", "Acceptance check"], path)
    except (OSError, UnicodeError):
        fail(f"Cannot read {path}")
    expected = {f"{prefix}{i}" for prefix, count in zip("EBITRAD", (5, 5, 5, 5, 5, 3, 2)) for i in range(1, count + 1)}
    if len(table) != len(expected) or {row["ID"] for row in table} != expected or not all(all(row.values()) for row in table):
        fail("Expected all 30 distinct benchmark cases with a task and acceptance check")
    return {row["ID"]: {"prompt": row["Task"], "check": row["Acceptance check"]} for row in table}


def target(checkout, provider, profile):
    if not re.fullmatch(r"[a-f0-9]{40}(?:[a-f0-9]{24})?", checkout) or not checkout.strip("0"):
        fail("Use the full starting commit hash for checkout")
    if provider not in PROVIDERS or profile not in PROFILES or (profile == "local" and provider not in ("kilo", "pi")):
        fail("Unknown provider or execution profile. Only Kilo and Pi support local trials.")
    if provider == "pi" and profile != "local":
        fail("Pi requires the local profile.")


def template(checkout, provider, profile, strategy=None, billing="metered", goal=None):
    target(checkout, provider, profile)
    if strategy is not None and not label(strategy):
        fail("Invalid strategy")
    empty = dict.fromkeys(("model", "controls", "passed", "verified", *MEASURES))
    empty.update(billing=billing, goal=goal)
    if profile == "local":
        if billing == "subscription":
            fail("Local trials cannot use subscription billing")
        empty["workers"] = None
    return [{"task": task, "checkout": checkout, "provider": provider, "profile": profile, "strategy": strategy, **empty}
            for task in catalog()]


def valid_allowance(value):
    if not isinstance(value, dict) or value.keys() != {"batch", "order", *WINDOWS}:
        return False
    if not re.fullmatch("[a-f0-9]{32}", label(value["batch"]) or "") or not valid(value["order"]) or not value["order"]:
        return False
    for key in WINDOWS:
        sample = value[key]
        if sample is None:
            continue
        if (not isinstance(sample, dict) or sample.keys() != {"used_pct", "reset"}
                or not valid(sample["used_pct"], True) or sample["used_pct"] > 100
                or not valid(sample["reset"]) or not sample["reset"]):
            return False
    return True


def trials(path, strict=False, project=False):
    strict = strict or project
    tasks, targets = {}, set()
    expected = catalog() if strict and not project else None
    fields = ("provider", "profile", "billing", "goal", "model", "strategy", "controls", "effort", "run", "workers")
    for number, row in rows(path, trial=True):
        task, checkout, provider, profile = (label(row.get(key)) for key in ("task", "checkout", "provider", "profile"))
        if not all((task, checkout, provider, profile)) or task in tasks:
            fail(f"{path}:{number}: expected a unique task, checkout, provider and profile")
        if type(row.get("passed")) is not bool or not valid(row.get("retries")) or not valid(row.get("elapsed_ms")):
            fail(f"{path}:{number}: expected boolean passed and nonnegative integers retries and elapsed_ms")
        for key in ("cost_usd", "quota_units", "escaped_defects", "tokens", "premium_tokens"):
            if row.get(key) is not None and not valid(row[key], key in DECIMALS):
                fail(f"{path}:{number}: invalid {key}")
        if row.get("tokens") is not None and row.get("premium_tokens") is not None and row["premium_tokens"] > row["tokens"]:
            fail(f"{path}:{number}: premium_tokens exceeds tokens")
        if row.get("verified") is not None and type(row["verified"]) is not bool:
            fail(f"{path}:{number}: invalid verified")
        billing, goal = row.get("billing", "metered"), row.get("goal")
        if billing not in BILLING or (goal is not None and label(goal) not in PRIMARY):
            fail(f"{path}:{number}: invalid billing or goal")
        if profile == "local" and billing == "subscription":
            fail(f"{path}:{number}: local trials cannot use subscription billing")
        identity = (provider, profile, billing, goal)
        if strict:
            target(checkout, provider, profile)
            if expected is not None and task not in expected:
                fail(f"{path}:{number}: unknown task")
            model, strategy, controls = (label(row.get(key)) for key in ("model", "strategy", "controls"))
            if any(not value or value.lower() in ("inherit", "unknown") for value in (model, strategy, controls)):
                fail(f"{path}:{number}: expected observed model, strategy and controls")
            if profile == "local":
                if not re.fullmatch(r"(?:qwen/)?qwen[0-9][a-z0-9._+-]*", model, re.I) or not valid(row.get("workers")) or row["workers"] != 1:
                    fail(f"{path}:{number}: local trials require one worker and the observed Qwen model")
            identity += (model, strategy, controls)
            if project:
                if goal is not None or row.keys() - {*fields, *MEASURES, "task", "checkout", "passed", "verified", "list_usd", "allowance"}:
                    fail(f"{path}:{number}: use the project trial fields without a goal")
                if row.get("list_usd") is not None and not valid(row["list_usd"], True):
                    fail(f"{path}:{number}: invalid list_usd")
                if row.get("allowance") is not None and not valid_allowance(row["allowance"]):
                    fail(f"{path}:{number}: invalid allowance")
                effort, run = label(row.get("effort")), label(row.get("run"))
                if any(not value or value.lower() in ("inherit", "unknown") for value in (effort, run)):
                    fail(f"{path}:{number}: expected observed effort and a run label")
                workers = row.get("workers")
                limit = 1 if profile == "economy" else LIMITS[provider]
                if not valid(workers) or not 1 <= workers <= limit:
                    fail(f"{path}:{number}: expected 1 to {limit} concurrent workers")
                if not row["elapsed_ms"] or row.get("tokens") == 0:
                    fail(f"{path}:{number}: elapsed_ms and measured tokens must be positive")
                identity += (effort, run, workers)
        tasks[task] = row
        targets.add(identity)
    if len(targets) != 1:
        fail(f"{path}: expected one consistent trial configuration")
    if expected is not None and expected.keys() != tasks.keys():
        fail(f"{path}: missing tasks {', '.join(sorted(expected.keys() - tasks.keys()))}")
    group = list(tasks.values())
    summary = {
        **dict(zip(fields, targets.pop())),
        "tasks": len(tasks),
        "pass_rate": sum(row["passed"] for row in group) / len(tasks),
        **{key: measure(group, key) for key in MEASURES},
    }
    if strict:
        for key in MEASURES:
            if summary[key]["missing"]:
                summary[key]["sum"] = None
        missing = {key: [task for task, row in tasks.items() if row.get(key) is None] for key in (*MEASURES, "verified")}
        optional = {"quota_units"}
        if summary["billing"] == "subscription":
            optional.update(("premium_tokens", "cost_usd"))
        summary["missing"] = {key: ids for key, ids in missing.items() if ids and key not in optional}
        summary["unknown_optional"] = {key: ids for key, ids in missing.items() if ids and key in optional}
        summary["unverified"] = [task for task, row in tasks.items() if row.get("verified") is False]
        summary["failed"] = [task for task, row in tasks.items() if row["passed"] is False]
        summary["defects"] = [task for task, row in tasks.items() if row.get("escaped_defects")]
    return tasks, summary


def delta(a, b):
    if a is None or b is None:
        return None
    if type(a) is float or type(b) is float:
        return float(Decimal(str(b)) - Decimal(str(a)))
    return b - a


def compare(first, second, strict=False, project=False, attempts=None):
    tasks, left = trials(first, strict, project)
    other, right = trials(second, strict, project)
    if attempts is not None:
        attempts["A"].extend(tasks.values())
        attempts["B"].extend(other.values())
    if tasks.keys() != other.keys() or any(row["checkout"] != other[task]["checkout"] for task, row in tasks.items()):
        fail("The trials need the same tasks and the same checkout for each task")
    pairs = {}
    for task, a in tasks.items():
        b = other[task]
        pairs[task] = {
            "checkout": a["checkout"],
            "passed": [a["passed"], b["passed"]],
            "verified": [a.get("verified"), b.get("verified")],
            "delta": {key: delta(a.get(key), b.get(key)) for key in MEASURES},
        }
    totals = {key: None if left[key]["missing"] or right[key]["missing"] else delta(left[key]["sum"], right[key]["sum"])
              for key in MEASURES}
    result = {"A": left, "B": right, "pairs": pairs, "delta": totals}
    if strict or project:
        controls = PROJECT_CONTROLS if project else ("provider", "controls", "billing", "goal")
        if any(left[key] != right[key] for key in controls):
            fail(f"Match {', '.join(controls)} for a tuning decision")
        if "local" in (left["profile"], right["profile"]) and (left["profile"], left["model"]) != (right["profile"], right["model"]):
            fail("Keep both local trials on the same Kilo profile and Qwen model")
        settings = PROJECT_SETTINGS if project else SETTINGS
        changed = [key for key in settings if left[key] != right[key]]
        if len(changed) != 1:
            fail(f"Change exactly one of {', '.join(settings)}")
        blocked = []
        for name, summary in (("A", left), ("B", right)):
            if summary["missing"]:
                blocked.append(f"{name} missing evidence")
            if summary["unverified"]:
                blocked.append(f"{name} incomplete verification")
            if summary["failed"]:
                blocked.append(f"{name} failed tasks")
            if summary["defects"]:
                blocked.append(f"{name} escaped defects")
        if project:
            if left["effort"] == "cli-default" or left["effort"].startswith("requested-"):
                blocked.append("missing observed effort")
            if any(pair["delta"]["retries"] > 0 for pair in pairs.values()):
                blocked.append("more retries on a task")
            if right["billing"] == "metered" and totals["cost_usd"] is not None and totals["cost_usd"] > 0:
                blocked.append("increased cost_usd")
            faster = sum(pair["delta"]["elapsed_ms"] < 0 for pair in pairs.values())
            if totals["elapsed_ms"] >= 0 or faster * 2 <= len(pairs):
                blocked.append("need lower total time and a majority of faster tasks")
            tradeoffs = [key for key in ("tokens", "premium_tokens", "cost_usd", "quota_units")
                         if totals[key] is not None and totals[key] > 0]
            result.update(setting=changed[0], faster=faster, tradeoffs=tradeoffs, blocked=blocked)
            return result
        default = "balanced"
        allowed = ()
        if right["billing"] == "subscription":
            default = {"fast": "speed", "quality": "quality", "economy": "economy"}.get(right["profile"], "balanced")
            allowed = {"speed": PRIMARY["economy"], "economy": PRIMARY["speed"]}.get(right["goal"] or default, ())
        goal = right["goal"] or default
        primary = ("cost_usd",) if goal == "economy" and right["billing"] == "metered" else PRIMARY[goal]
        increased = [key for key, value in totals.items() if value is not None and value > 0]
        blocked.extend(f"increased {key}" for key in increased if key not in allowed)
        result.update(setting=changed[0], goal=goal, primary=primary, tradeoffs=[key for key in increased if key in allowed],
                      blocked=blocked, gate="blocked" if blocked else "pass")
    return result


def recommend(result):
    if result["blocked"]:
        return "Keep the baseline. Resolve the blockers before tuning."
    if not any(result["delta"][key] is not None and result["delta"][key] < 0 for key in result["primary"]):
        return "Keep the baseline. No measured primary improvement."
    key = result["setting"]
    note = " Check increased " + ", ".join(result["tradeoffs"]) + " and subscription limits." if result["tradeoffs"] else ""
    return f"Repeat the pair independently before considering {key} {result['B'][key]} for {result['B']['provider']}." + note


def api_list(group):
    cost = measure(group, "list_usd")
    total = None if cost["missing"] else cost["sum"]
    accepted = None
    if all(row.get("verified") is not None and row.get("escaped_defects") is not None for row in group):
        accepted = sum(row["passed"] and row["verified"] and row["escaped_defects"] == 0 for row in group)
    return {"attempts": len(group), "accepted": accepted, "list_usd": total,
            "list_usd_per_accepted": total / accepted if accepted and total is not None else None}


def account_usage(group):
    ordered = sorted((row["allowance"] for row in group if row.get("allowance")), key=lambda item: item["order"])
    result = {}
    for key in WINDOWS:
        samples = [item[key] for item in ordered if item[key] is not None]
        summary = dict(readings=len(samples), first_pct=None, last_pct=None, change_pp=None)
        result[key] = summary
        if len(ordered) != len(group) or not samples:
            summary["status"] = "missing"
        elif len({item["batch"] for item in ordered}) != 1:
            summary["status"] = "multiple batches"
        elif any(b["order"] != a["order"] + 1 for a, b in zip(ordered, ordered[1:])):
            summary["status"] = "inconsistent order"
        else:
            values = [sample["used_pct"] for sample in samples]
            summary.update(first_pct=values[0], last_pct=values[-1])
            if len(samples) < len(group):
                summary["status"] = "missing readings"
            elif len({sample["reset"] for sample in samples}) != 1:
                summary["status"] = "reset"
            elif any(b < a for a, b in zip(values, values[1:])):
                summary["status"] = "decrease"
            elif values[-1] == values[0]:
                summary["status"] = "below resolution"
            else:
                summary.update(status="observed", change_pp=delta(values[0], values[-1]))
    return result


def project_report(paths):
    if len(paths) < 2 or len(paths) % 2:
        fail(USAGE)
    rounds, runs, blocked = [], set(), []
    attempts = {"A": [], "B": []}
    reference = None
    for first, second in zip(paths[::2], paths[1::2], strict=True):
        result = compare(first, second, project=True, attempts=attempts)
        rounds.append(result)
        tasks = {task: pair["checkout"] for task, pair in result["pairs"].items()}
        settings = tuple(result[side][key] for side in ("A", "B") for key in (*PROJECT_CONTROLS, *PROJECT_SETTINGS))
        if reference is not None and reference != (tasks, settings):
            fail("Repeat the same tasks, checkouts, controls and settings in A and B order")
        reference = tasks, settings
        for side in ("A", "B"):
            run = result[side]["run"]
            if run in runs:
                fail("Use a fresh run label for each trial")
            runs.add(run)
        blocked.extend(f"pair {len(rounds)}: {reason}" for reason in result["blocked"])
    count = rounds[0]["A"]["tasks"]
    pilot = len(rounds) < 2 or count < 5
    if pilot:
        blocked.insert(0, "need at least five tasks and two independent pairs")
    key = rounds[0]["setting"]
    candidate = rounds[0]["B"]
    advice = "Keep the baseline. Resolve the blockers before tuning."
    if not blocked:
        advice = (f"Consider {key} {candidate[key]} for these {candidate['provider']} tasks only. "
                  "Review individual results and usage limits with the user before any change.")
    report = {"evidence": "pilot" if pilot else "repeated", "tasks": count, "setting": key, "blocked": blocked,
              "recommendation": advice, "rounds": rounds}
    group = attempts["A"] + attempts["B"]
    if any("list_usd" in row or "allowance" in row for row in group):
        report["api_list"] = {side: api_list(rows) for side, rows in attempts.items()}
        report["allowance"] = account_usage(group)
    return report


def selftest():
    def rejected(function, *args):
        try:
            function(*args)
        except Fail:
            return True
        return False

    def save(path, records):
        write(path, "\n".join(map(json.dumps, records)))

    def command(name, *paths):
        with redirect_stdout(StringIO()) as stream:
            status = run([name, *map(str, paths)])
        return status, json.loads(stream.getvalue())

    with tempfile.TemporaryDirectory() as folder:
        first, second = Path(folder) / "first", Path(folder) / "second"
        legacy = {"agent": "implementor", "model": "actual", "profile": "bound", "effort": "high", "seconds": 9}
        current = {"agent": "reviewer", "provider": "codex", "profile": "fast", "asked_model": "one"}
        write(first, "\n".join(map(json.dumps, [legacy, current, {**current, "observed_model": "two", "duration_ms": 200, "input": 0}])))
        old, new = report(first)
        cases = {
            "historical binding": old["provider"] == "claude" and old["profile"] is None and old["binding_profile"] == "bound",
            "model time": old["seconds"]["sum"] == 9 and old["duration_ms"]["sum"] is None,
            "known labels only": new["model"] == {"mismatches": 1, "compared": 1, "missing": 1},
            "zero vs missing": new["input"] == {"sum": 0, "missing": 1} and new["output"]["missing"] == 2,
            "observations": new["observed_models"] == {"unknown": 1, "two": 1} and old["observed_models"] == {"actual": 1},
        }
        counts = dict(legacy, input=20, output=8, cache_read=14, cache_write=0)
        save(first, [counts, dict(counts, cache_read=None), dict(counts, output=False), dict(counts, tokens=50)])
        cases["legacy Claude totals"] = report(first)[0]["tokens"] == {"sum": 92, "missing": 2}
        save(first, [dict(counts, provider="codex"), dict(counts, provider="claude")])
        cases["provider totals"] = [group["tokens"]["sum"] for group in report(first)] == [None, 42]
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
        write(first, json.dumps(events, indent=2))
        observed = command("observe", first)[1]
        cases["account privacy"] = "private" not in json.dumps(observed) and observed["cost_usd"] is observed["quota_units"] is None
        cases["account windows"] = (observed["rate_limits_source"] == "app_server" and
                                    observed["rate_limits"]["primary"] == {"used_percent": 0, "window_minutes": 300, "resets_at": 12345} and
                                    observed["rate_limits"]["secondary"]["used_percent"] == 20.5)
        cases["cumulative"] = [observed[key] for key in ("tokens", "input", "cache_read", "output", "reasoning_output")] == [15, 6, 3, 6, 4]
        save(first, [*events, update("private-b", {"totalTokens": 3})])
        cases["thread isolation"] = (rejected(observe, first) and rejected(observe, first, "absent") and
                                     command("observe", first, "--thread", "private-a")[1]["tokens"] == 15 and
                                     observe(first, "private-b")["input"] is None)
        save(first, [update("a", {"inputTokens": False, "cachedInputTokens": -1, "outputTokens": 0})])
        invalid = observe(first)
        cases["invalid counters"] = invalid["tokens"] is invalid["cache_read"] is invalid["input"] is None and invalid["output"] == 0
        write(first, "[{}")
        cases["broken events"] = rejected(observe, first)
        save(first, [{**current, **observed, "status": "stopped"}])
        grouped = report(first)[0]
        cases["summary"] = (grouped["statuses"] == {"stopped": 1} and grouped["rate_limit_snapshots"] == 1 and
                            grouped["usage_sources"] == {"app_server": 1} and grouped["tokens"] == {"sum": 15, "missing": 0})
        alias = {**legacy, "asked_model": "haiku", "model": "claude-haiku-4-5-20251001"}
        write(first, "\n".join(map(json.dumps, [alias, {**alias, "asked_model": "claude-haiku-3-5"}])))
        cases["family vs version"] = report(first)[0]["model"] == {"mismatches": 1, "compared": 2, "missing": 0}
        trial = {"task": "T01", "checkout": "abc", "provider": "claude", "profile": "quality", "passed": True, "retries": 1, "elapsed_ms": 500}
        write(first, json.dumps(trial))
        write(second, json.dumps({**trial, "profile": "fast", "passed": False, "cost_usd": 1.25}))
        summary = compare(first, second)
        cases["matched trials"] = summary["A"]["pass_rate"] == 1 and summary["B"]["pass_rate"] == 0 and summary["A"]["cost_usd"]["sum"] is None
        for key, value in (("checkout", "other"), ("task", "T02"), ("passed", "false"), ("retries", -1), ("cost_usd", float("nan"))):
            write(second, json.dumps({**trial, key: value}))
            cases[key] = rejected(compare, first, second)
        commit = "a" * 40
        empty = template(commit, "codex", "balanced", "initial")
        cases["catalog"] = len(empty) == 30 and "D2" in catalog() and "I5" in catalog()
        cases["no local cloud"] = rejected(template, commit, "codex", "local")
        cases["full checkout"] = rejected(template, "abc", "codex", "fast")
        save(first, empty)
        cases["empty template"] = rejected(trials, first, True)
        a = [dict(row, model="base", controls="f1", verified=True, passed=True, retries=0, elapsed_ms=50,
                  tokens=100, premium_tokens=10, cost_usd=0.1, escaped_defects=0) for row in empty]
        b = [dict(row, profile="fast") for row in a]
        save(first, a)
        save(second, b)
        result = compare(first, second, True)
        cases["neutral"] = result["gate"] == "pass" and recommend(result).startswith("Keep")
        b[0].update(cost_usd=0, elapsed_ms=40, tokens=50, premium_tokens=0)
        save(second, reversed(b))
        result = compare(first, second, True)
        cases["paired"] = result["pairs"]["E1"]["delta"]["tokens"] == -50 and result["delta"]["premium_tokens"] == -10
        cases["advice"] = result["delta"]["cost_usd"] == -0.1 and result["gate"] == "pass" and "profile fast" in recommend(result)
        cases["gate exit"] = command("gate", first, second)[0] == 0
        save(second, [dict(b[0], cost_usd=None), *b[1:]])
        status, incomplete = command("validate", second)
        cases["validation exit"] = status == 1 and incomplete["missing"] == {"cost_usd": ["E1"]} and incomplete["cost_usd"]["sum"] is None
        status, advice = command("recommend", first, second)
        cases["blocked exit"] = status == command("gate", first, second)[0] == 1 and advice["recommendation"].startswith("Keep")
        write(second, json.dumps(b[0])[:-1] + ', "passed": true}')
        cases["duplicate field"] = rejected(trials, second)
        for key in (*RESOURCES, "escaped_defects", "verified"):
            save(second, [b[0], dict(b[1], **{key: None}), *b[2:]])
            if key == "elapsed_ms":
                cases["missing time"] = rejected(compare, first, second, True)
            else:
                result = compare(first, second, True)
                cases[f"missing {key}"] = result["gate"] == "blocked" and result["delta"].get(key) is None and recommend(result).startswith("Keep")
        for key, value in (("cost_usd", 1), ("tokens", 160), ("premium_tokens", 21), ("elapsed_ms", 65), ("retries", 1),
                           ("escaped_defects", 1), ("verified", False), ("passed", False)):
            save(second, [b[0], dict(b[1], **{key: value}), *b[2:]])
            result = compare(first, second, True)
            cases[f"gate {key}"] = result["gate"] == "blocked" and recommend(result).startswith("Keep")
        for name, records in {
            "partial": b[:-1],
            "duplicate": [*b, b[0]],
            "unknown task": [dict(b[0], task="Z5"), *b[1:]],
            "invalid count": [dict(b[0], tokens=False), *b[1:]],
            "premium subset": [dict(b[0], premium_tokens=51), *b[1:]],
            "mixed models": [dict(b[0], model="other"), *b[1:]],
            "unknown controls": [dict(row, controls="unknown") for row in b],
            "provider": [dict(row, provider="claude") for row in b],
            "controls": [dict(row, controls="f2") for row in b],
            "multiple settings": [dict(row, strategy="other") for row in b],
            "same settings": a,
        }.items():
            save(second, records)
            cases[name] = rejected(compare, first, second, True)
        local = [dict(row, provider="kilo", model="Qwen3-Example", workers=1, profile="local", cost_usd=0, premium_tokens=0) for row in a]
        target(local[0]["checkout"], "pi", "local")
        cases["Pi rejects a cloud trial"] = rejected(target, local[0]["checkout"], "pi", "fast")
        save(first, local)
        candidate = [dict(row, strategy="bounded", tokens=80) for row in local]
        save(second, candidate)
        result = compare(first, second, True)
        cases["sequential local"] = result["gate"] == "pass" and "strategy bounded" in recommend(result)
        for key, value in (("workers", True), ("workers", 2), ("model", "other"), ("model", "Qwen3-Other"), ("profile", "fast")):
            save(second, [dict(row, **{key: value}) for row in candidate])
            cases[f"local {key} {value}"] = rejected(compare, first, second, True)
        with redirect_stdout(StringIO()) as stream:
            run(["template", commit, "codex", "balanced", "initial", "--billing", "subscription", "--goal", "speed"])
        cases["subscription template"] = all(row["billing"] == "subscription" and row["goal"] == "speed"
                                             for row in map(json.loads, stream.getvalue().splitlines()))
        sub = [dict(row, billing="subscription", premium_tokens=None, cost_usd=None) for row in a]
        fast = [dict(row, profile="fast", elapsed_ms=40, tokens=110) for row in sub]
        save(first, sub)
        save(second, fast)
        status, advice = command("recommend", first, second)
        cases["speed tradeoff"] = (status == 0 and advice["primary"] == ["elapsed_ms"] and advice["tradeoffs"] == ["tokens"] and
                                   advice["delta"]["quota_units"] is advice["delta"]["cost_usd"] is None and
                                   "subscription limits" in advice["recommendation"] and command("validate", first)[0] == 0)
        for key, value in (("verified", False), ("verified", None), ("escaped_defects", 1), ("escaped_defects", None),
                           ("passed", False), ("tokens", None), ("retries", 1)):
            save(second, [dict(fast[0], **{key: value}), *fast[1:]])
            cases[f"subscription guard {key} {value}"] = command("gate", first, second)[0] == 1
        for key, value in (("quota_units", -1), ("goal", "other"), ("billing", "other"), ("goal", "speed"), ("billing", "metered")):
            save(second, [dict(row, **{key: value}) for row in fast])
            cases[f"subscription {key} {value}"] = rejected(compare, first, second, True)
        save(second, [dict(row, profile="economy", elapsed_ms=60, tokens=90) for row in sub])
        status, advice = command("recommend", first, second)
        cases["economy tradeoff"] = status == 0 and advice["tradeoffs"] == ["elapsed_ms"] and "profile economy" in advice["recommendation"]
        save(second, [dict(row, profile="quality", elapsed_ms=30) for row in sub])
        cases["quality goal"] = command("recommend", first, second)[1]["recommendation"].startswith("Keep")
        save(first, [dict(row, goal="balanced") for row in sub])
        save(second, [dict(row, goal="balanced") for row in fast])
        cases["explicit conservative goal"] = command("gate", first, second)[0] == 1
        save(first, [dict(row, quota_units=0.1) for row in sub])
        save(second, [dict(row, strategy="new", quota_units=0.2) for row in sub])
        status, advice = command("gate", first, second)
        cases["measured quota increase"] = status == 1 and advice["delta"]["quota_units"] == 3.0
        repeat_a, repeat_b = Path(folder) / "repeat-a", Path(folder) / "repeat-b"
        project = [dict(row, task=f"case-{index}", run="a", effort="medium", workers=1)
                   for index, row in enumerate(sub[:5])]
        candidate = [dict(row, model="candidate", run="b", elapsed_ms=40) for row in project]
        save(first, project[:3])
        save(second, [dict(row, escaped_defects=None) for row in candidate[:3]])
        status, pilot = command("project", first, second)
        cases["project pilot"] = (status == 0 and pilot["evidence"] == "pilot" and pilot["recommendation"].startswith("Keep")
                                  and pilot["rounds"][0]["delta"]["elapsed_ms"] == -30
                                  and pilot["rounds"][0]["delta"]["escaped_defects"] is None)
        save(first, project)
        save(second, reversed(candidate))
        save(repeat_a, [dict(row, run="a2", elapsed_ms=51) for row in project])
        repeat = [dict(row, run="b2", elapsed_ms=41) for row in candidate]
        save(repeat_b, repeat)
        paths = (first, second, repeat_a, repeat_b)
        advice = command("project", *paths)[1]
        cases["project repeats"] = (advice["evidence"] == "repeated" and not advice["blocked"]
                                    and advice["recommendation"].startswith("Consider model candidate"))
        unknown = [path.with_suffix(".missing") for path in paths]
        for effort in ("cli-default", "requested-medium", "requested-high"):
            for path, records in zip(unknown, (project, candidate, project, repeat), strict=True):
                save(path, [dict(row, run=path.name, effort=effort) for row in records])
            advice = command("project", *unknown)[1]
            cases[f"unobserved {effort}"] = advice["blocked"] == ["pair 1: missing observed effort", "pair 2: missing observed effort"]
        cases["project repeated files"] = rejected(project_report, [first, second, first, second])
        cases["project missing side"] = rejected(project_report, paths[:-1])
        cases["project single pair"] = command("project", first, second)[1]["recommendation"].startswith("Keep")
        for key, value in (("verified", False), ("passed", False), ("escaped_defects", None), ("escaped_defects", 1),
                           ("tokens", None), ("elapsed_ms", 100), ("retries", 2)):
            save(repeat_b, [dict(repeat[0], **{key: value}), *repeat[1:]])
            advice = command("project", *paths)[1]
            cases[f"project blocker {key} {value}"] = advice["blocked"] and advice["recommendation"].startswith("Keep")
        save(repeat_b, [repeat[0], repeat[1], *(dict(row, elapsed_ms=52) for row in repeat[2:])])
        cases["project majority"] = command("project", *paths)[1]["recommendation"].startswith("Keep")
        for key, value in (("checkout", "abc"), ("checkout", "e" * 40), ("workers", True), ("workers", 4), ("workers", 2),
                           ("provider", "claude"), ("profile", "fast"), ("effort", "high"), ("run", "a2"), ("tokens", 0),
                           ("controls", "other"), ("strategy", "other"), ("model", "different"), ("extra", True)):
            save(repeat_b, [dict(row, **{key: value}) for row in repeat])
            cases[f"project mismatch {key} {value}"] = rejected(project_report, paths)
        for key, value in (("workers", 2), ("strategy", "independent")):
            save(second, [dict(row, run="b", **{key: value}) for row in project])
            cases[f"project axis {key}"] = command("project", first, second)[1]["setting"] == key
        save(second, candidate)
        save(repeat_a, [dict(row, run="a2", checkout="e" * 40) for row in project])
        save(repeat_b, [dict(row, checkout="e" * 40) for row in repeat])
        cases["project changed repeat inputs"] = rejected(project_report, paths)
        save(first, [dict(row, billing="metered", cost_usd=1, premium_tokens=10) for row in project])
        save(second, [dict(row, billing="metered", cost_usd=2, premium_tokens=10, tokens=110) for row in candidate])
        pair = command("project", first, second)[1]["rounds"][0]
        cases["project metered increase"] = pair["blocked"] == ["increased cost_usd"] and "tokens" in pair["tradeoffs"]
    errors = [name for name, result in cases.items() if not result]
    if errors:
        fail(f"benchmark selftest failed: {', '.join(errors)}")
    print(f"benchmark selftest passed: {len(cases)} checks")


def run(args):
    if args == ["selftest"]:
        return selftest()
    status = 0
    if args[:1] == ["report"] and len(args) <= 2:
        path = Path(args[1]) if len(args) == 2 else milestone_logs() / RUN_LOG
        result = [] if len(args) == 1 and not path.exists() else report(path)
    elif args[:1] == ["observe"]:
        parser = argparse.ArgumentParser(prog="python -m tools.benchmark observe")
        parser.add_argument("path", type=Path)
        parser.add_argument("--thread")
        result = observe(**vars(parser.parse_args(args[1:])))
    elif args == ["cases"]:
        result = catalog()
    elif args[:1] == ["template"]:
        parser = argparse.ArgumentParser(prog="python -m tools.benchmark template")
        parser.add_argument("checkout")
        parser.add_argument("provider")
        parser.add_argument("profile")
        parser.add_argument("strategy", nargs="?")
        parser.add_argument("--billing", choices=BILLING, default="metered")
        parser.add_argument("--goal", choices=PRIMARY)
        for row in template(**vars(parser.parse_args(args[1:]))):
            print(json.dumps(row))
        return
    elif len(args) == 2 and args[0] == "validate":
        _, result = trials(Path(args[1]), strict=True)
        status = int(bool(result["missing"] or result["unverified"]))
    elif args[:1] == ["project"]:
        result = project_report(list(map(Path, args[1:])))
    elif len(args) == 3 and args[0] in ("compare", "gate", "recommend"):
        result = compare(Path(args[1]), Path(args[2]), strict=args[0] != "compare")
        if args[0] == "recommend":
            result["recommendation"] = recommend(result)
        status = int(result.get("gate") == "blocked")
    else:
        fail(USAGE)
    print(json.dumps(result, indent=2))
    return status


if __name__ == "__main__":
    main(run)
