import json
import math
import re
import tempfile
from collections import defaultdict
from contextlib import redirect_stdout
from decimal import Decimal
from io import StringIO
from pathlib import Path

from tools._lib import ROOT, Fail, fail, main, milestone_logs, read, read_table, write
from tools.agent_report import RUN_LOG
from tools.provider import PROVIDERS
from tools.routing import PROFILES, unique

USAGE = ("usage: python -m tools.benchmark report [PATH] | cases | template CHECKOUT PROVIDER PROFILE [STRATEGY] | "
         "validate FILE | compare A B | gate A B | recommend A B | selftest")
RESOURCES = ("elapsed_ms", "tokens", "premium_tokens", "cost_usd")
MEASURES = ("retries", "escaped_defects", *RESOURCES)
SETTINGS = ("profile", "model", "strategy")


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
    values = [row[key] for row in group if valid(row.get(key), key in ("cost_usd", "seconds"))]
    total = float(sum(Decimal(str(value)) for value in values)) if key == "cost_usd" else sum(values)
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
    if provider not in PROVIDERS or profile not in PROFILES or (profile == "local" and provider != "kilo"):
        fail("Unknown provider or execution profile. Only Kilo supports local trials.")


def template(checkout, provider, profile, strategy=None):
    target(checkout, provider, profile)
    if strategy is not None and not label(strategy):
        fail("Invalid strategy")
    empty = dict.fromkeys(("model", "controls", "passed", "verified", *MEASURES))
    if profile == "local":
        empty["workers"] = None
    return [{"task": task, "checkout": checkout, "provider": provider, "profile": profile, "strategy": strategy, **empty}
            for task in catalog()]


def trials(path, strict=False):
    tasks, targets = {}, set()
    expected = catalog() if strict else None
    for number, row in rows(path, trial=True):
        task, checkout, provider, profile = (label(row.get(key)) for key in ("task", "checkout", "provider", "profile"))
        if not all((task, checkout, provider, profile)) or task in tasks:
            fail(f"{path}:{number}: expected a unique task, checkout, provider and profile")
        if type(row.get("passed")) is not bool or not valid(row.get("retries")) or not valid(row.get("elapsed_ms")):
            fail(f"{path}:{number}: expected boolean passed and nonnegative integers retries and elapsed_ms")
        for key in ("cost_usd", "escaped_defects", "tokens", "premium_tokens"):
            if row.get(key) is not None and not valid(row[key], key == "cost_usd"):
                fail(f"{path}:{number}: invalid {key}")
        if row.get("tokens") is not None and row.get("premium_tokens") is not None and row["premium_tokens"] > row["tokens"]:
            fail(f"{path}:{number}: premium_tokens exceeds tokens")
        if row.get("verified") is not None and type(row["verified"]) is not bool:
            fail(f"{path}:{number}: invalid verified")
        identity = (provider, profile)
        if strict:
            target(checkout, provider, profile)
            if task not in expected:
                fail(f"{path}:{number}: unknown task")
            model, strategy, controls = (label(row.get(key)) for key in ("model", "strategy", "controls"))
            if any(not value or value.lower() in ("inherit", "unknown") for value in (model, strategy, controls)):
                fail(f"{path}:{number}: expected observed model, strategy and controls")
            if profile == "local":
                if not re.fullmatch(r"(?:qwen/)?qwen[0-9][a-z0-9._+-]*", model, re.I) or not valid(row.get("workers")) or row["workers"] != 1:
                    fail(f"{path}:{number}: local trials require one worker and the observed Qwen model")
            identity += (model, strategy, controls)
        tasks[task] = row
        targets.add(identity)
    if len(targets) != 1:
        fail(f"{path}: expected one consistent trial configuration")
    if strict and expected.keys() != tasks.keys():
        fail(f"{path}: missing tasks {', '.join(sorted(expected.keys() - tasks.keys()))}")
    group = list(tasks.values())
    summary = {
        **dict(zip(("provider", "profile", "model", "strategy", "controls"), targets.pop())),
        "tasks": len(tasks),
        "pass_rate": sum(row["passed"] for row in group) / len(tasks),
        **{key: measure(group, key) for key in MEASURES},
    }
    if strict:
        for key in MEASURES:
            if summary[key]["missing"]:
                summary[key]["sum"] = None
        missing = {key: [task for task, row in tasks.items() if row.get(key) is None] for key in (*MEASURES, "verified")}
        summary["missing"] = {key: ids for key, ids in missing.items() if ids}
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


def compare(first, second, strict=False):
    tasks, left = trials(first, strict)
    other, right = trials(second, strict)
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
    if strict:
        if left["provider"] != right["provider"] or left["controls"] != right["controls"]:
            fail("Match provider and controls for a tuning decision")
        if "local" in (left["profile"], right["profile"]) and (left["profile"], left["model"]) != (right["profile"], right["model"]):
            fail("Keep both local trials on the same Kilo profile and Qwen model")
        changed = [key for key in SETTINGS if left[key] != right[key]]
        if len(changed) != 1:
            fail("Change exactly one of profile, model or strategy")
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
        blocked.extend(f"increased {key}" for key, value in totals.items() if value is not None and value > 0)
        result.update(setting=changed[0], blocked=blocked, gate="blocked" if blocked else "pass")
    return result


def recommend(result):
    if result["blocked"]:
        return "Keep the baseline. Resolve the blockers before tuning."
    if not any(result["delta"][key] < 0 for key in RESOURCES):
        return "Keep the baseline. No measured resource improvement."
    key = result["setting"]
    return f"Repeat the pair independently before considering {key} {result['B'][key]} for {result['B']['provider']}."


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
        save(first, local)
        candidate = [dict(row, strategy="bounded", tokens=80) for row in local]
        save(second, candidate)
        result = compare(first, second, True)
        cases["sequential local"] = result["gate"] == "pass" and "strategy bounded" in recommend(result)
        for key, value in (("workers", True), ("workers", 2), ("model", "other"), ("model", "Qwen3-Other"), ("profile", "fast")):
            save(second, [dict(row, **{key: value}) for row in candidate])
            cases[f"local {key} {value}"] = rejected(compare, first, second, True)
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
    elif args == ["cases"]:
        result = catalog()
    elif len(args) in (4, 5) and args[0] == "template":
        for row in template(*args[1:]):
            print(json.dumps(row))
        return
    elif len(args) == 2 and args[0] == "validate":
        _, result = trials(Path(args[1]), strict=True)
        status = int(bool(result["missing"] or result["unverified"]))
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
