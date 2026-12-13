import json
import tempfile
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

from tools import benchmark_series
from tools._lib import ROOT, Fail, fail, read, rel, write


def selftest():
    checks = {}
    tmp = ROOT / "docs/milestones/tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=tmp) as folder:
        root = Path(folder)
        suite = root / "suite.json"
        exe = str(root / "test-cli")
        calls = []
        codex = ("--provider", "codex", "--model", "gpt-6-luna", "--effort", "medium")
        kilo = ("--provider", "kilo", "--model", "Qwen3-Example")

        class Offline:
            MODELS = ("gpt-6-luna",)
            stops = None
            starts = 0
            version = "1"

            @staticmethod
            def validate_prompt(prompt):
                if prompt.startswith("@"):
                    fail("Invalid prompt")

            @staticmethod
            def validate_model(model):
                if model != "Qwen3-Example":
                    fail("Invalid model")

            @classmethod
            def preflight(cls, executable, model):
                cls.starts += 1
                return dict(version=cls.version)

            @classmethod
            def invoke(cls, executable, model, effort, prompt, timeout):
                if executable != exe or timeout != 180:
                    fail("Wrong CLI configuration")
                calls.append((model, effort, prompt))
                if cls.stops == len(calls):
                    fail("Interrupted")
                if len(calls) == 1:
                    command("other", *kilo, refused="lock")
                if effort is None:
                    return dict(model=model, effort=None, answer="private", tokens=None)
                return dict(model=None, effort=None, tokens=17, answer=" private\n", cost_usd=0.01)

        def command(name, *args, dry=False, refused=""):
            argv = [rel(suite), rel(root / name), "--cli", exe, *args]
            if not dry:
                argv.append("--execute")
            with redirect_stdout(StringIO()) as output:
                try:
                    benchmark_series.run(argv, Offline)
                except Fail as error:
                    if refused and refused in str(error):
                        return
                    raise
            if refused or "private" in output.getvalue():
                fail("Expected refusal or private output")
            return json.loads(output.getvalue())

        def rows(name):
            return [json.loads(line) for line in read(root / name).splitlines()]

        cases = [dict(task=f"x{i}", checkout="a" * 40, prompt=f"prompt{i}", expected=expected)
                 for i, expected in enumerate(("private", "Private", "DEFERRED-implementation", "DEFERRED-review"))]
        write(suite, json.dumps({"cases": cases}))
        plan = command("out", *codex, dry=True)
        command("out", *codex, "--max-calls", "7", refused="exceeds")
        command("out", *codex[:-2], refused="explicit")
        command("out", *kilo, "--effort", "high", refused="Omit")
        command("out", *kilo, "--model", "other", refused="Invalid model")
        checks["preview"] = plan["calls"] == 8 and plan["dry_run"] and not Offline.starts and not (root / "out").exists()
        result = command("out", *codex)
        command("out", *codex, refused="fresh")
        command("out", *codex, "--resume", refused="already")
        checks["one client"] = Offline.starts == 1 and not (root / "other").exists()
        checks["prompts only"] = calls == [("gpt-6-luna", "medium", f"prompt{i}") for i in range(4)] * 2
        raw = rows("out/raw.jsonl")
        checks["trials"] = [row["trial"] for row in raw] == ["R1"] * 4 + ["R2"] * 4
        checks["grades"] = ([row["passed"] for row in raw] == [True, False, None, None] * 2
                            and result["failed"] == 2 and result["deferred"] == 4)
        checks["measurements"] = (result["tokens"] == 136 and result["cost_usd"] == 0.08
                                  and all(row["elapsed_ms"] > 0 and row["cost_usd"] == 0.01 for row in raw))
        blind = rows("out/blind.jsonl")
        checks["blind"] = (len({item["id"] for item in blind}) == 8 and all(set(item) == {"task", "id", "answers"} for item in blind)
                           and {item["id"]: item["answers"] for item in blind} ==
                           {item["id"]: [item["parts"][0]["answer"]] for item in raw})
        calls.clear()
        Offline.stops = 3
        command("partial", *kilo, refused="Interrupted")
        prefix = rows("partial/raw.jsonl")
        checks["no retry"] = len(calls) == 3 and len(prefix) == 2 and not (root / "partial/blind.jsonl").exists()
        resume = (*kilo, "--resume")
        command("partial", *resume, "--max-calls", "8", refused="exceeds")
        command("partial", *codex, "--resume", refused="original")
        write(suite, json.dumps({"cases": cases[::-1]}))
        command("partial", *resume, refused="original")
        write(suite, json.dumps({"cases": cases}))
        Offline.version = "2"
        command("partial", *resume, refused="metadata")
        Offline.version = "1"
        path = root / "partial/raw.jsonl"
        saved = read(path)
        write(path, saved.replace("private", "changed"))
        command("partial", *resume, refused="checkpoint")
        write(path, saved)
        preview = command("partial", *resume, dry=True)
        checks["resume preview"] = preview["remaining"] == 6 and preview["attempts"] == 3 and len(calls) == 3
        result = command("partial", *resume)
        raw = rows("partial/raw.jsonl")
        checks["resume"] = (raw[:2] == prefix and len(raw) == 8 and result["attempts"] == 9 and len(calls) == 9
                            and calls[3] == ("Qwen3-Example", None, "prompt2"))
        checks["no estimates"] = (all(row["tokens"] is None and not {"cost_usd", "list_usd", "allowance"}.intersection(row)
                                      for row in raw) and "cost_usd" not in result and "tokens" not in result)
        parts = [dict(prompt=prompt, expected="private") for prompt in ("first", "second")]
        write(suite, json.dumps({"cases": [dict(task="group", checkout="b" * 40, parts=parts)]}))
        command("bad", *kilo, refused="one prompt")
        write(suite, json.dumps({"cases": [cases[0], dict(cases[1], prompt="@file")]}))
        command("bad", *kilo, refused="Invalid prompt")
        checks["validate before execution"] = len(calls) == 9 and not (root / "bad").exists()
    errors = [name for name, result in checks.items() if not result]
    if errors:
        fail(f"benchmark_series selftest failed: {', '.join(errors)}")
    print(f"benchmark_series selftest passed: {len(checks)} checks")


if __name__ == "__main__":
    selftest()
