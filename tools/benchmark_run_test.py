import json
import re
import tempfile
import threading
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

from tools import benchmark, benchmark_claude, benchmark_run
from tools._lib import ROOT, Fail, fail, read, rel, write


def selftest():
    checks = {}
    tmp = ROOT / "docs/milestones/tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=tmp) as folder:
        root = Path(folder)
        path = root / "suite.json"
        exe = str(root / "test-cli")
        calls = []

        class Offline:
            validate_prompt = staticmethod(benchmark_claude.validate_prompt)
            starts = 0
            barrier = None
            limit = None

            @classmethod
            def preflight(cls, executable):
                cls.starts += 1
                return {"version": "1.2.3", "subscription": "max"}

            @classmethod
            def invoke(cls, executable, model, effort, prompt, timeout):
                if executable != exe or timeout != 120:
                    fail("Wrong CLI configuration")
                calls.append((model, prompt))
                if cls.limit == len(calls):
                    fail("Usage limit")
                if cls.barrier and len(calls) <= 4:
                    cls.barrier.wait(timeout=5)
                answer = "  private\n" if model == "sonnet" else "Private"
                short = dict(used_pct=12 if prompt == "second" else 11, reset=1800000000)
                week = dict(used_pct=9, reset=1800400000 if prompt != "last" else 1801004800)
                return dict(model=f"claude-{model}-4", effort=effort, answer=answer, tokens=None if prompt == "last" else 7,
                            list_usd=None if prompt == "prompt1" else 0.0001252,
                            allowance=dict(five_hour=None if prompt == "prompt1" else short, seven_day=week))

        def command(name, *args, dry=False, refused=""):
            argv = [rel(path), rel(root / name), *args]
            if not dry:
                argv.extend(["--execute", "--cli", exe])
            with redirect_stdout(StringIO()) as output:
                try:
                    benchmark_run.run(argv, Offline)
                except Fail as error:
                    if refused and refused in str(error):
                        return
                    raise
            if refused or "private" in output.getvalue():
                fail("Expected refusal or private output")
            return json.loads(output.getvalue())

        def rows(name):
            return [json.loads(line) for line in read(root / name).splitlines()]

        cases = [dict(task=f"x{i}", checkout="a" * 40, prompt=f"prompt{i}", expected="private") for i in range(2)]
        write(path, json.dumps({"cases": cases}))
        plan = command("out", dry=True)
        command("out", "--max-calls", "7", refused="exceeds")
        command("out", "--workers-b", "4", refused="exactly one")
        workers = ("--model-b", "sonnet", "--workers-b", "4", "--pairs", "1")
        command("out", *workers, refused="independent prompt")
        checks["preview and limits"] = plan["calls"] == 8 and plan["dry_run"] and not Offline.starts and not (root / "out").exists()
        result = command("out")
        command("out", refused="fresh")
        checks["no overwrite"] = Offline.starts == 1 and len(calls) == 8
        raw = rows("out/raw.jsonl")
        checks["order"] = [row["trial"] for row in raw] == ["A", "B", "B", "A", "B2", "A2", "A2", "B2"]
        batch = raw[0]["allowance"]["batch"]
        checks["invocation order"] = (re.fullmatch("[a-f0-9]{32}", batch) and
                                      all(row["allowance"]["batch"] == batch and row["allowance"]["order"] == i
                                          for i, row in enumerate(raw, 1)))
        trials = {(name, row["task"]): row for name in ("A", "B", "A2", "B2") for row in rows(f"out/{name}.jsonl")}
        checks["matched observations"] = all(trials[row["trial"], row["task"]]["allowance"] == row["allowance"] for row in raw)
        checks["list prices"] = all(row["list_usd"] == (0.0001252 if row["task"] == "x0" else None)
                                    and row.get("cost_usd") is row.get("quota_units") is None for row in trials.values())
        checks["prompts only"] = [prompt for _, prompt in calls] == ["prompt0", "prompt0", "prompt1", "prompt1"] * 2
        blind = rows("out/blind.jsonl")
        checks["blind"] = (len({item["id"] for item in blind}) == 8 and all(set(item) == {"task", "id", "answers"} for item in blind)
                           and {item["id"]: item["answers"] for item in blind} ==
                           {item["id"]: [item["parts"][0]["answer"]] for item in raw})
        paths = [root / "out" / (name + ".jsonl") for name in ("A", "B", "A2", "B2")]
        report = benchmark.project_report(paths)
        first = report["rounds"][0]
        checks["grading"] = (result["failed"] == 4 and first["A"]["pass_rate"] == 1 and first["B"]["pass_rate"] == 0
                             and first["B"]["unverified"] == [] and first["A"]["escaped_defects"]["sum"] is None)
        checks["metadata"] = (result["effort"] == "cli-default" and first["A"]["tokens"]["sum"] == 14
                              and first["A"]["elapsed_ms"]["sum"] > 0 and first["A"]["retries"]["sum"] == 0
                              and all("private" not in read(name) for name in paths)
                              and json.loads(read(root / "out/manifest.json"))["cli"]["version"] == "1.2.3")
        checks["controls"] = command("repeat")["controls"] == result["controls"]
        checks["runs"] = rows("out/A.jsonl")[0]["run"] != rows("repeat/A.jsonl")[0]["run"]
        checks["separate batches"] = batch != rows("repeat/A.jsonl")[0]["allowance"]["batch"]
        calls.clear()
        Offline.limit = 2
        command("stop", refused="Usage limit")
        command("stop", refused="fresh")
        checks["no retry"] = len(calls) == 2 and len(rows("stop/raw.jsonl")) == 1 and not (root / "stop/A.jsonl").exists()
        Offline.limit = None
        parts = [dict(prompt=prompt, expected="private") for prompt in ("first", "second", "third", "last")]
        write(path, json.dumps({"cases": [dict(task="group", checkout="b" * 40, parts=parts)]}))
        calls.clear()
        Offline.barrier = threading.Barrier(4)
        parallel_args = ("--model-b", "sonnet", "--workers-a", "4", "--pairs", "1", "--effort", "medium")
        group = command("group", *parallel_args)
        pair = benchmark.project_report([root / "group/A.jsonl", root / "group/B.jsonl"])["rounds"][0]
        checks["concurrency"] = (pair["setting"] == "workers" and pair["A"]["workers"] == 4 and pair["B"]["workers"] == 1
                                 and pair["A"]["effort"] == "medium" and pair["delta"]["tokens"] is None and group["calls"] == 8)
        parallel, serial = rows("group/A.jsonl")[0], rows("group/B.jsonl")[0]
        checks["price per case"] = parallel["list_usd"] == serial["list_usd"] == 0.0005008
        checks["parallel snapshots"] = (parallel["allowance"]["five_hour"] == dict(used_pct=12, reset=1800000000)
                                        and parallel["allowance"]["seven_day"] is None)
        checks["serial snapshots"] = (serial["allowance"]["five_hour"]["used_pct"] == 11 and
                                      serial["allowance"]["seven_day"]["reset"] == 1801004800)
        parts[0]["prompt"] = "prompt1"
        write(path, json.dumps({"cases": [dict(task="partial", checkout="b" * 40, parts=parts)]}))
        calls.clear()
        command("partial", *parallel_args)
        partial = rows("partial/A.jsonl")[0]
        checks["partial measurements"] = partial["list_usd"] is partial["allowance"]["five_hour"] is None
        write(path, '{"cases":[],"cases":[]}')
        command("bad", refused="duplicate JSON")
        write(path, json.dumps({"cases": [cases[0], cases[0]]}))
        command("bad", refused="unique task")
        write(path, json.dumps({"cases": [cases[0], dict(cases[1], prompt="@file")]}))
        command("bad", refused="plain excerpt")
        checks["validate before execution"] = len(calls) == 8 and not (root / "bad").exists()
    errors = [name for name, result in checks.items() if not result]
    if errors:
        fail(f"benchmark_run selftest failed: {', '.join(errors)}")
    print(f"benchmark_run selftest passed: {len(checks)} checks")
