import argparse
import json
import math
import secrets
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from tools import benchmark, benchmark_run
from tools._lib import ROOT, fail, git_ok, main, rel
from tools.reports import checked, save
from tools.routing import PI_MODEL
from tools.workers import digest, load, temporary


def collect(options, adapter, manifest, plan, jobs):
    folder = manifest.parent
    raw = checked(folder / "raw.jsonl")
    blind = checked(folder / "blind.jsonl")
    if not all(git_ok("check-ignore", "-q", "--", rel(path)) for path in (folder, raw, blind)):
        fail("Choose an ignored output folder")
    records = []
    attempts = 0
    if options.resume:
        state = load(rel(manifest), 65536)
        if any(state.get(key) != value for key, value in plan.items()):
            fail("Resume requires the original suite, executable and settings")
        attempts = state.get("attempts")
        if not benchmark.valid(attempts) or attempts > 240 or raw.stat().st_size > 256 * 1024**2:
            fail("Invalid benchmark checkpoint")
        records = [row for _, row in benchmark.rows(raw)]
        snapshots = state.get("snapshots")
        if len(records) > min(attempts, len(jobs)) or not isinstance(snapshots, list) or digest(records) not in snapshots:
            fail("The private results do not match the checkpoint")
        if blind.exists():
            fail("The series already has blind results")
    elif folder.exists():
        fail("Choose a fresh ignored output folder or use --resume")
    remaining = jobs[len(records):]
    needed = attempts + len(remaining)
    if needed > options.max_calls:
        fail(f"Series needs {needed} calls including earlier attempts and exceeds --max-calls")
    if not options.execute:
        print(json.dumps({"dry_run": True, **plan, "attempts": attempts, "remaining": len(remaining)}))
        return
    if remaining:
        plan["cli"] = adapter.preflight(options.cli, options.model)
        if options.resume and plan["cli"] != state.get("cli"):
            fail("CLI metadata changed since the series started")
    if not options.resume:
        folder.mkdir(mode=0o700, parents=True)
        benchmark_run.save_rows(raw, [])
    snapshot = digest(records)
    for trial, case in remaining:
        part = case["parts"][0]
        attempts += 1
        plan.update(attempts=attempts, snapshots=[snapshot])
        save(manifest, json.dumps(plan, indent=2) + "\n")
        started = time.perf_counter_ns()
        reply = adapter.invoke(options.cli, options.model, options.effort, part["prompt"], options.timeout)
        elapsed = math.ceil((time.perf_counter_ns() - started) / 1_000_000)
        if reply["model"] not in (options.model, None) or reply["effort"] not in (options.effort, None):
            fail("Observed an unexpected model or effort")
        tokens = reply["tokens"]
        if tokens is not None and (not benchmark.valid(tokens) or not tokens):
            fail("Expected a positive token measurement or null")
        expected = part["expected"].strip()
        passed = None if expected.startswith("DEFERRED-") else reply["answer"].strip() == expected
        row = dict(id=secrets.token_hex(16), trial=trial, task=case["task"], checkout=case["checkout"],
                   parts=[reply], elapsed_ms=elapsed, tokens=tokens, passed=passed, attempt=attempts)
        for key in ("cost_usd", "list_usd"):
            if key in reply:
                if reply[key] is not None and not benchmark.valid(reply[key], decimal=True):
                    fail("Invalid reported price")
                row[key] = reply[key]
        records.append(row)
        snapshot = digest(records)
        plan["snapshots"].append(snapshot)
        save(manifest, json.dumps(plan, indent=2) + "\n")
        save(raw, "".join(json.dumps(record) + "\n" for record in records))
    benchmark_run.save_rows(blind, (dict(id=row["id"], task=row["task"], answers=[row["parts"][0]["answer"]])
                                   for row in sorted(records, key=lambda row: row["id"])))
    result = dict(dry_run=False, calls=len(records), attempts=attempts, controls=plan["controls"],
                  failed=sum(row["passed"] is False for row in records),
                  deferred=sum(row["passed"] is None for row in records))
    for key in ("tokens", "cost_usd", "list_usd"):
        total = benchmark.measure(records, key)
        if not total["missing"]:
            result[key] = total["sum"]
    print(json.dumps(result))


def run(args, adapter=None):
    if args == ["selftest"]:
        from tools import benchmark_codex, benchmark_pi, benchmark_series_test

        benchmark_pi.selftest()
        benchmark_codex.selftest()
        return benchmark_series_test.selftest()
    parser = argparse.ArgumentParser(prog="python -m tools.benchmark_series", allow_abbrev=False,
                                     epilog="Run python -m tools.benchmark_series selftest for offline checks.")
    parser.add_argument("suite", help="Ignored JSON suite with one prompt per case")
    parser.add_argument("output", help="Private folder in an ignored project tmp folder")
    parser.add_argument("--provider", choices=("pi", "codex"), required=True)
    parser.add_argument("--cli", required=True, help="Absolute path to the CLI executable")
    parser.add_argument("--model", help="Required for Codex. Pi uses the pinned Strata model.")
    parser.add_argument("--effort", choices=("medium", "high"))
    parser.add_argument("--repeats", type=int, default=2)
    parser.add_argument("--timeout", type=int, default=180, help="Seconds per session")
    parser.add_argument("--max-calls", type=int, default=12, help="Limit across all attempts including interrupted calls")
    parser.add_argument("--execute", action="store_true", help="Send prompts through the CLI and save private results")
    parser.add_argument("--resume", action="store_true", help="Continue an interrupted series with matching settings")
    options = parser.parse_args(args)
    if not 1 <= options.repeats <= 10 or not 1 <= options.timeout <= 600 or not 1 <= options.max_calls <= 240:
        fail("Use 1 to 10 repeats, 1 to 600 seconds and a limit of 1 to 240 calls")
    if not Path(options.cli).is_absolute():
        fail("Use --cli with an absolute executable path")
    if options.provider == "pi":
        if adapter is None:
            from tools import benchmark_pi as adapter
        if options.effort:
            fail("Omit --effort for Pi")
        if options.model is None:
            options.model = PI_MODEL
        adapter.validate_model(options.model)
    else:
        if adapter is None:
            from tools import benchmark_codex as adapter
        if not options.effort or options.model not in adapter.MODELS:
            fail("Use a supported Codex model and an explicit --effort")
    try:
        cases = benchmark_run.load_cases(options.suite, 1, adapter.validate_prompt)
        if any(len(case["parts"]) != 1 for case in cases):
            fail("Use exactly one prompt per case")
        manifest = temporary(str(Path(options.output) / "manifest.json"))
        if len(cases) * options.repeats > options.max_calls:
            fail(f"Series needs {len(cases) * options.repeats} calls and exceeds --max-calls")
        jobs = [(f"R{number}", case) for number in range(1, options.repeats + 1) for case in cases]
        plan = dict(provider=options.provider, model=options.model, effort=options.effort, timeout=options.timeout,
                    suite=digest(cases), repeats=options.repeats, cases=len(cases), calls=len(jobs))
        plan["controls"] = digest([plan, options.cli])
        if not options.execute:
            return collect(options, adapter, manifest, plan, jobs)
        lock = checked(ROOT / "docs/milestones/tmp/benchmark_series.sqlite3")
        lock.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(lock, timeout=0)) as database:
            database.execute("BEGIN IMMEDIATE")
            collect(options, adapter, manifest, plan, jobs)
    except sqlite3.Error:
        fail("Could not lock this worktree for a single benchmark series")
    except (OSError, UnicodeError, ValueError, RecursionError):
        fail("Could not read the benchmark suite or access private results")


if __name__ == "__main__":
    main(run)
