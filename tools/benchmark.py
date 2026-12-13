import json
import math
import re
import tempfile
from collections import defaultdict
from pathlib import Path

from tools._lib import Fail, fail, main, milestone_logs, write
from tools.agent_report import RUN_LOG

USAGE = "usage: python -m tools.benchmark report [PATH] | compare A B | selftest"


def rows(path):
    try:
        with path.open(encoding="utf-8") as handle:
            for number, line in enumerate(handle, 1):
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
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
    values = [row[key] for row in group if valid(row.get(key), key in ("cost_usd", "seconds"))]
    return {"sum": sum(values) if values else None, "missing": len(group) - len(values)}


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
            "model": mismatches(group, "model"),
            "effort": mismatches(group, "effort"),
            **{key: measure(group, key) for key in ("duration_ms", "seconds", "input", "output", "cache_read", "cache_write", "cost_usd")},
        })
    return result


def trials(path):
    tasks, group, targets = {}, [], set()
    for number, row in rows(path):
        task, checkout, provider, profile = (label(row.get(key)) for key in ("task", "checkout", "provider", "profile"))
        if not all((task, checkout, provider, profile)) or task in tasks:
            fail(f"{path}:{number}: expected a unique task, checkout, provider and profile")
        if type(row.get("passed")) is not bool or not valid(row.get("retries")) or not valid(row.get("elapsed_ms")):
            fail(f"{path}:{number}: expected boolean passed and nonnegative integers retries and elapsed_ms")
        for key in ("cost_usd", "escaped_defects"):
            if row.get(key) is not None and not valid(row[key], key == "cost_usd"):
                fail(f"{path}:{number}: invalid {key}")
        tasks[task] = checkout
        targets.add((provider, profile))
        group.append(row)
    if len(targets) != 1:
        fail(f"{path}: expected one provider and profile")
    provider, profile = targets.pop()
    return tasks, {
        "provider": provider,
        "profile": profile,
        "tasks": len(tasks),
        "pass_rate": sum(row["passed"] for row in group) / len(tasks),
        **{key: measure(group, key) for key in ("retries", "elapsed_ms", "cost_usd", "escaped_defects")},
    }


def compare(first, second):
    tasks, left = trials(first)
    other, right = trials(second)
    if tasks != other:
        fail("The trials need the same tasks and the same checkout for each task")
    return {"A": left, "B": right}


def selftest():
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
        }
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
            try:
                compare(first, second)
            except Fail:
                cases[key] = True
            else:
                cases[key] = False
    errors = [name for name, result in cases.items() if not result]
    if errors:
        fail(f"benchmark selftest failed: {', '.join(errors)}")
    print(f"benchmark selftest passed: {len(cases)} checks")


def run(args):
    if args == ["selftest"]:
        return selftest()
    if args[:1] == ["report"] and len(args) <= 2:
        path = Path(args[1]) if len(args) == 2 else milestone_logs() / RUN_LOG
        result = [] if len(args) == 1 and not path.exists() else report(path)
    elif args[:1] == ["compare"] and len(args) == 3:
        result = compare(Path(args[1]), Path(args[2]))
    else:
        fail(USAGE)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main(run)
