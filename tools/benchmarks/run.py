import argparse
import json
import math
import secrets
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from tools import benchmark
from tools._lib import fail, git_ok, main, rel
from tools.benchmarks import claude
from tools.benchmarks.trials import target
from tools.reports import save
from tools.routing import unique
from tools.workers import bounded, digest, temporary

PROVIDER = "claude"
MODELS = ("sonnet", "haiku", "opus")


def load_cases(path, workers, validate_prompt):
    try:
        suite = json.loads(bounded(temporary(path), 8 * 1024**2).decode("utf-8"), object_pairs_hook=unique)
    except (ValueError, RecursionError):
        fail("Expected a UTF-8 JSON suite")
    if not isinstance(suite, dict) or suite.keys() != {"cases"} or not isinstance(suite["cases"], list) or not suite["cases"]:
        fail("Expected a nonempty cases list")
    seen = set()
    for case in suite["cases"]:
        if not isinstance(case, dict) or set(case) not in ({"task", "checkout", "prompt", "expected"}, {"task", "checkout", "parts"}):
            fail("Each case needs task, checkout and either prompt and expected or a parts list")
        task = benchmark.label(case["task"])
        if not task or task in seen:
            fail("Expected a unique task label")
        seen.add(task)
        target(benchmark.label(case["checkout"]) or "", PROVIDER, "balanced")
        if "parts" not in case:
            case["parts"] = [{"prompt": case.pop("prompt"), "expected": case.pop("expected")}]
        parts = case["parts"]
        if not isinstance(parts, list) or len(parts) < workers:
            fail("Each case needs at least one independent prompt per worker")
        for part in parts:
            if not isinstance(part, dict) or part.keys() != {"prompt", "expected"}:
                fail("Each part needs prompt and expected")
            for value in part.values():
                if not isinstance(value, str) or not value.strip() or "\0" in value or len(value.encode("utf-8")) > 1024**2:
                    fail("Use nonempty prompt and expected text of at most 1 MiB each")
            validate_prompt(part["prompt"])
        if len({part["prompt"].strip() for part in parts}) != len(parts):
            fail("Use distinct prompts within a case")
    return suite["cases"]


def measure(parts, workers, invoke):
    active = peak = 0
    lock = threading.Lock()

    def session(part):
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
        try:
            return invoke(part["prompt"])
        finally:
            with lock:
                active -= 1

    started = time.perf_counter_ns()
    replies = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for offset in range(0, len(parts), workers):
            replies.extend(pool.map(session, parts[offset:offset + workers]))
    passed = all(reply["answer"].strip() == part["expected"].strip() for reply, part in zip(replies, parts, strict=True))
    elapsed = math.ceil((time.perf_counter_ns() - started) / 1_000_000)
    tokens = [reply["tokens"] for reply in replies]
    if any(value is not None and (not benchmark.valid(value) or not value) for value in tokens):
        fail("Expected positive token measurements or null")
    total = None if None in tokens else sum(tokens)
    if total is not None and not benchmark.valid(total):
        fail("Token total is too large")
    prices = benchmark.measure(replies, "list_usd")
    price = None if prices["missing"] else prices["sum"]
    if price is not None and not benchmark.valid(price, decimal=True):
        fail("List price total is too large")
    allowance = {}
    for key in claude.WINDOWS:
        windows = [(reply.get("allowance") or {}).get(key) for reply in replies]
        if workers == 1:
            allowance[key] = windows[-1]
        elif None in windows or len({window["reset"] for window in windows}) != 1:
            allowance[key] = None
        else:
            allowance[key] = max(windows, key=lambda window: window["used_pct"])
    return dict(id=secrets.token_hex(16), parts=replies, workers=peak, passed=passed, elapsed_ms=elapsed,
                tokens=total, list_usd=price, allowance=allowance)


def save_rows(path, records):
    save(path, "".join(json.dumps(row) + "\n" for row in records), exclusive=True)


def collect(folder, cases, plan, invoke):
    records, efforts, models = [], set(), {}
    batch = secrets.token_hex(16)
    try:
        for pair in range(plan["pairs"]):
            for index, case in enumerate(cases):
                for side in ("AB" if (pair + index) % 2 == 0 else "BA"):
                    config = plan[side]
                    trial = side + (str(pair + 1) if pair else "")
                    result = measure(case["parts"], config["workers"], lambda prompt: invoke(config["model"], prompt))
                    result["allowance"].update(batch=batch, order=len(records) + 1)
                    records.append(dict(trial=trial, task=case["task"], checkout=case["checkout"], **result))
                    if result["workers"] != config["workers"]:
                        fail("Peak concurrency did not match the requested worker count")
                    for reply in result["parts"]:
                        if models.setdefault(side, reply["model"]) != reply["model"]:
                            fail("Observed model changed during the experiment")
                        efforts.add(reply["effort"])
                    if len(efforts - {None}) > 1:
                        fail("Observed effort changed during the experiment")
                    if len(models) == 2 and (models["A"] == models["B"]) != (plan["A"]["model"] == plan["B"]["model"]):
                        fail("Observed models did not match the comparison")
    finally:
        save_rows(folder / "raw.jsonl", records)
    effort = next(iter(efforts)) if None not in efforts else (
        "cli-default" if plan["effort"] is None else "requested-" + plan["effort"])
    trials = {}
    for record in records:
        trial = record["trial"]
        row = {key: record[key] for key in ("task", "checkout", "passed", "elapsed_ms", "workers", "tokens", "list_usd", "allowance")}
        trials.setdefault(trial, []).append(dict(row, provider=plan["provider"], profile="balanced", billing="subscription",
                                                 model=models[trial[0]], effort=effort, controls=plan["controls"],
                                                 strategy=plan["strategy"], run=plan["runs"][trial],
                                                 retries=0, verified=True, escaped_defects=None))
    save_rows(folder / "blind.jsonl", (dict(id=row["id"], task=row["task"], answers=[item["answer"] for item in row["parts"]])
                                     for row in sorted(records, key=lambda row: row["id"])))
    for trial, rows in trials.items():
        save_rows(folder / (trial + ".jsonl"), rows)
    return {"effort": effort, "models": models, "failed": sum(not row["passed"] for row in records)}


def run(args, adapter=claude):
    if args == ["selftest"]:
        from tools.benchmarks import run_test

        claude.selftest()
        return run_test.selftest()
    parser = argparse.ArgumentParser(prog="python -m tools.benchmarks.run", allow_abbrev=False,
                                     epilog="Run python -m tools.benchmarks.run selftest for offline checks.")
    parser.add_argument("suite", help="Ignored JSON suite in a template tmp folder")
    parser.add_argument("output", help="New folder in an ignored template tmp folder")
    parser.add_argument("--execute", action="store_true", help="Send prompts through the CLI and save private results")
    parser.add_argument("--cli", help="Absolute path to the CLI executable for --execute")
    parser.add_argument("--model-a", choices=MODELS, default="sonnet")
    parser.add_argument("--model-b", choices=MODELS, default="haiku")
    parser.add_argument("--workers-a", type=int, default=1)
    parser.add_argument("--workers-b", type=int, default=1)
    parser.add_argument("--effort", choices=("default", "medium", "high"), default="default")
    parser.add_argument("--pairs", type=int, default=2)
    parser.add_argument("--timeout", type=int, default=120, help="Seconds per session")
    parser.add_argument("--max-calls", type=int, default=120)
    options = parser.parse_args(args)
    if not 1 <= options.pairs <= 10 or not 1 <= options.timeout <= 600 or not 1 <= options.max_calls <= 240:
        fail("Use 1 to 10 pairs, 1 to 600 seconds and a limit of 1 to 240 calls")
    if min(options.workers_a, options.workers_b) < 1:
        fail("Choose positive worker counts")
    if (options.model_a == options.model_b) == (options.workers_a == options.workers_b):
        fail("Change exactly one of model or workers")
    try:
        cases = load_cases(options.suite, max(options.workers_a, options.workers_b), adapter.validate_prompt)
        calls = 2 * options.pairs * sum(len(case["parts"]) for case in cases)
        if calls > options.max_calls:
            fail(f"Suite needs {calls} calls and exceeds --max-calls")
        manifest = temporary(str(Path(options.output) / "manifest.json"))
        folder = manifest.parent
        if folder.exists() or not git_ok("check-ignore", "-q", "--", rel(folder)):
            fail("Choose a fresh ignored output folder")
        plan = dict(provider=PROVIDER, strategy="isolated-excerpts", grading="exact-strip", suite=digest(cases),
                    cases=len(cases), calls=calls, pairs=options.pairs, timeout=options.timeout,
                    effort=None if options.effort == "default" else options.effort,
                    A=dict(model=options.model_a, workers=options.workers_a),
                    B=dict(model=options.model_b, workers=options.workers_b))
        if not options.execute:
            print(json.dumps({"dry_run": True, **plan}))
            return
        if not options.cli or not Path(options.cli).is_absolute():
            fail("Use --cli with an absolute executable path for --execute")
        folder.mkdir(mode=0o700, parents=True)
        started = time.perf_counter_ns()
        plan["cli"] = adapter.preflight(options.cli)
        plan["controls"] = digest(plan)
        plan["preflight_ms"] = math.ceil((time.perf_counter_ns() - started) / 1_000_000)
        plan["runs"] = {side + (str(pair) if pair > 1 else ""): secrets.token_hex(16)
                        for pair in range(1, options.pairs + 1) for side in "AB"}
        save(manifest, json.dumps(plan, indent=2) + "\n", exclusive=True)

        def invoke(model, prompt):
            return adapter.invoke(options.cli, model, plan["effort"], prompt, options.timeout)

        result = collect(folder, cases, plan, invoke)
        elapsed = math.ceil((time.perf_counter_ns() - started) / 1_000_000)
        print(json.dumps({"dry_run": False, "calls": calls, "elapsed_ms": elapsed, "controls": plan["controls"], **result}))
    except (OSError, UnicodeError):
        fail("Could not read the benchmark suite or save results in a new private folder")


if __name__ == "__main__":
    main(run)
