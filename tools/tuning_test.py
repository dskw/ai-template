import datetime
import json
import re
import sys
import tempfile
from pathlib import Path

from tools._lib import ROOT, fail, read, run, write, write_bytes


def selftest():
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        reviews = root / "docs/reviews"
        for pattern in ("tools/*.py", "tools/providers/*.py", "tools/tuning.html"):
            for path in ROOT.glob(pattern):
                write_bytes(root / path.relative_to(ROOT), path.read_bytes())

        def command(*paths, refused=""):
            code, output = run([sys.executable, "-B", "-m", "tools.tuning", *paths], cwd=root)
            if (refused and (not code or refused not in output)) or (not refused and code):
                fail(f"tuning selftest: expected {refused or 'success'}, got {output}")
            return output.strip()

        checkout = "a" * 40
        baseline = dict(checkout=checkout, provider="codex", profile="balanced", billing="subscription",
                        controls="private-controls", model="base", effort="medium", strategy="standard",
                        workers=1, passed=True, verified=True, retries=0, elapsed_ms=120, tokens=50, escaped_defects=0)

        def trials(change, count=5, pairs=2, problem=None, **controls):
            paths = []
            for index in range(pairs * 2):
                path = f"private-{index}.jsonl"
                paths.append(path)
                config = {**baseline, **controls, "run": f"private-run-{index}"}
                if index % 2:
                    config.update(elapsed_ms=90)
                    config.update(change)
                rows = [dict(config, task=f"private-case-{i}") for i in range(count)]
                if problem and index == pairs * 2 - 1:
                    rows[0].update(problem)
                if index:
                    rows.reverse()
                write(root / path, "".join(json.dumps(row) + "\n" for row in rows))
            return paths

        def report(*paths):
            path = root / command(*paths)
            if path.parent != reviews or not re.fullmatch(r"[0-9]{8}-[0-9]{4}-Workflow-Tuning\.html", path.name):
                fail("expected a timestamped one-off report")
            page = read(path)
            path.unlink()
            if any(value in page for value in ("private-", checkout, "__TUNING_DATA__")):
                fail("the report leaked trial metadata or retained the placeholder")
            script = re.search(r'<script [^>]*type="application/json"[^>]*>(.*?)</script>', page, re.S)
            if not script:
                fail("missing inline report data")
            return json.loads(script[1])

        command("one", refused="usage: python -m tools.tuning")
        command("../outside", "B", refused="unsafe report path")
        for config in ({"provider": "codex", "workers": 4}, {"provider": "claude", "workers": 5},
                       {"provider": "antigravity", "workers": 4}, {"profile": "economy", "workers": 2},
                       {"provider": "kilo", "profile": "local", "model": "Qwen3", "billing": "metered", "workers": 2}):
            command(*trials({"strategy": "split"}, **config), refused="worker")
        command(*trials({"model": "other", "workers": 2}), refused="Change exactly one")
        if reviews.exists():
            fail("invalid trials wrote a report")
        pilot = report(*trials({"model": "other"}, pairs=1, count=3, problem={"escaped_defects": None, "tokens": None}))
        first = pilot["rounds"][0]
        if (pilot["evidence"] != "pilot" or not pilot["recommendation"].startswith("Keep")
                or first["B"]["missing"]["tokens"] != ["Case 1"] or first["delta"]["tokens"] is not None
                or not all(word in " ".join(pilot["next_steps"]) for word in ("five", "tokens", "follow-up"))):
            fail("a pilot needs complete measurements and independent repeats")
        repeated = report(*trials({"workers": 3, "tokens": 60}))
        if (repeated["blocked"] or "workers 3" not in repeated["recommendation"]
                or repeated["rounds"][1]["tradeoffs"] != ["tokens"]
                or repeated["rounds"][1]["delta"]["cost_usd"] is not None):
            fail("expected a scoped recommendation with measured tradeoffs")
        issue = dict(verified=False, passed=False, retries=1, escaped_defects=1, elapsed_ms=310)
        blocked = report(*trials({"model": "other"}, problem=issue))
        repeat = blocked["rounds"][1]
        if (not blocked["blocked"] or not blocked["recommendation"].startswith("Keep")
                or repeat["pairs"]["Case 1"]["delta"]["retries"] != 1
                or "Case 1 in pair 2" not in " ".join(blocked["next_steps"])
                or any(repeat["B"][key] != ["Case 1"] for key in ("unverified", "failed", "defects"))):
            fail("a regression in the repeat must block tuning and preserve case identity")
        cost = report(*trials({"model": "other", "cost_usd": 2}, billing="metered", cost_usd=1, premium_tokens=10))
        if not cost["blocked"] or "metered cost" not in " ".join(cost["next_steps"]):
            fail("a faster model cannot justify higher metered charges")
        local = report(*trials({"strategy": "split"}, provider="kilo", profile="local", model="Qwen3",
                               billing="metered", premium_tokens=0, cost_usd=0))
        if local["blocked"] or "security" not in local["recommendation"] or "one worker" not in " ".join(local["next_steps"]):
            fail("local strategy advice must retain one worker and all mandatory checks")
        for minutes in (0, 1):
            stamp = datetime.datetime.now() + datetime.timedelta(minutes=minutes)
            write(reviews / f"{stamp:%Y%m%d-%H%M}-Workflow-Tuning.html", "Keep this")
        command(*trials({"workers": 2}), refused="already exists")
        if any(read(path) != "Keep this" for path in reviews.iterdir()):
            fail("a repeated command changed an existing report or left a side file")
    print("tuning selftest passed")
