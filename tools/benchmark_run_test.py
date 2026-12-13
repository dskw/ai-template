import json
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
                return dict(model=f"claude-{model}-4", effort=effort, answer=answer, tokens=None if prompt == "last" else 7)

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
        group = command("group", "--model-b", "sonnet", "--workers-a", "4", "--pairs", "1", "--effort", "medium")
        pair = benchmark.project_report([root / "group/A.jsonl", root / "group/B.jsonl"])["rounds"][0]
        checks["concurrency"] = (pair["setting"] == "workers" and pair["A"]["workers"] == 4 and pair["B"]["workers"] == 1
                                 and pair["A"]["effort"] == "medium" and pair["delta"]["tokens"] is None and group["calls"] == 8)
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
