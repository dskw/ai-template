import datetime
import json
import re
import sys
import tempfile
from pathlib import Path

from tools._lib import ROOT, fail, read, run, write, write_bytes
from tools.routing import PI_MODEL


def selftest():
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        reviews = root / "docs/reviews"
        for pattern in ("tools/*.py", "tools/providers/*.py", "tools/benchmarks/*.py", "tools/benchmarks/tuning.html"):
            for path in ROOT.glob(pattern):
                write_bytes(root / path.relative_to(ROOT), path.read_bytes())

        def command(*paths, refused=""):
            code, output = run([sys.executable, "-B", "-m", "tools.benchmarks.tuning", *paths], cwd=root)
            if (refused and (not code or refused not in output)) or (not refused and code):
                fail(f"tuning selftest: expected {refused or 'success'}, got {output}")
            return output.strip()

        checkout = "a" * 40
        batch = "ab" * 16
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
            if any(value in page for value in ("private-", checkout, batch, "1900000000", "__TUNING_DATA__")):
                fail("the report leaked trial metadata or retained the placeholder")
            script = re.search(r'<script [^>]*type="application/json"[^>]*>(.*?)</script>', page, re.S)
            if not script:
                fail("missing inline report data")
            return json.loads(script[1])

        command("one", refused="usage: python -m tools.benchmarks.tuning")
        command("../outside", "B", refused="unsafe report path")
        for config in ({"provider": "codex", "workers": 4}, {"provider": "claude", "workers": 5},
                       {"provider": "antigravity", "workers": 4}, {"profile": "economy", "workers": 2},
                       {"provider": "pi", "profile": "local", "model": PI_MODEL, "effort": None, "billing": "metered", "workers": 2}):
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

        def measured(*, window=None, allowance=None, **change):
            paths = trials({"model": "other", "list_usd": 0.0002}, provider="claude", list_usd=0.0001)
            for index, name in enumerate(paths):
                rows = [json.loads(line) for line in read(root / name).splitlines()]
                for i, row in enumerate(rows):
                    order = (index // 2 * len(rows) + i) * 2 + 1 + (index + i + index // 2) % 2
                    weekly = dict(used_pct=30 + order / 100, reset=1900000000)
                    reading = dict(batch=batch, order=order, seven_day=weekly, five_hour=dict(used_pct=4, reset=1900000000))
                    row["allowance"] = reading
                    if order == 2:
                        weekly.update(window or {})
                        reading.update(allowance or {})
                        row.update(change)
                write(root / name, "".join(json.dumps(row) + "\n" for row in reversed(rows)))
            return paths

        measured_result = report(*measured())
        prices = measured_result["api_list"]
        usage = measured_result["allowance"]
        if (measured_result["blocked"] or measured_result["rounds"][0]["delta"]["cost_usd"] is not None
                or prices["A"]["list_usd"] != 0.001 or prices["B"]["list_usd_per_accepted"] != 0.0002
                or usage["seven_day"] != dict(readings=20, first_pct=30.01, last_pct=30.2, change_pp=0.19, status="observed")
                or usage["five_hour"]["change_pp"] is not None or usage["five_hour"]["status"] != "below resolution"):
            fail("expected separate API prices and ordered account readings across both sides and repeats")
        for field in ({"passed": False}, {"verified": False}, {"escaped_defects": 1}):
            price = report(*measured(**field))["api_list"]["B"]
            if price != dict(attempts=10, accepted=9, list_usd=0.002, list_usd_per_accepted=0.002 / 9):
                fail("the cost of unsuccessful attempts must count toward each accepted result")
        for field in ("escaped_defects", "verified", "list_usd"):
            price = report(*measured(**{field: None}))["api_list"]["B"]
            if price["list_usd_per_accepted"] is not None or price["list_usd"] != (None if field == "list_usd" else 0.002):
                fail("incomplete evidence cannot support a price per accepted result")
        zero = report(*trials({"model": "other", "passed": False}, provider="claude", list_usd=0))["api_list"]
        if zero["B"]["accepted"] != 0 or zero["B"]["list_usd_per_accepted"] is not None or zero["A"]["list_usd_per_accepted"] != 0:
            fail("distinguish zero price from zero accepted results")
        for field in ({"window": {"reset": 1900000001}}, {"window": {"used_pct": 29}}, {"allowance": {"seven_day": None}},
                      {"allowance": {"batch": "c" * 32}}, {"allowance": {"order": 1}}):
            if report(*measured(**field))["allowance"]["seven_day"]["change_pp"] is not None:
                fail("do not infer usage across resets, decreases, gaps, mixed batches or ambiguous order")
        for field in ({"window": {"used_pct": 101}}, {"window": {"reset": True}}, {"allowance": {"batch": "private"}},
                      {"allowance": {"order": 0}}, {"allowance": {"extra": "private"}}):
            command(*measured(**field), refused="invalid allowance")
        for price in (-1, float("inf"), True):
            command(*measured(list_usd=price), refused="invalid list_usd")
        local = report(*trials({"strategy": "split"}, provider="pi", profile="local", model=PI_MODEL, effort=None,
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
