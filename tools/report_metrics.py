from collections import Counter, defaultdict
from datetime import date

from tools import _lib, agent_report, benchmark, delivery, measurements, review_yield
from tools.provider import PROVIDERS


# a group of the agent table: a model that differs between its request and its transcript shows in the last two fields
GROUP = ("provider", "role", "tier", "asked_model", "observed_model")


def _runs(owners, unfinished):
    groups = defaultdict(list)
    if not owners:
        return groups
    roles = agent_report.agents()
    try:
        with (_lib.milestone_logs() / agent_report.RUN_LOG).open("rb") as log:
            for row in agent_report.entries(log):
                plan = benchmark.label(row.get("plan"))
                role = benchmark.label(row.get("agent"))
                if plan not in owners or row.get("run") or not role or benchmark.label(row.get("step")) in unfinished[plan]:
                    continue
                legacy = "provider" not in row and "invocation" not in row
                provider = "claude" if legacy else row.get("provider")
                tokens = row.get("tokens")
                if tokens is None and provider == "claude":
                    tokens = agent_report.claude_total(row)
                # a Codex run has the time of its tasks in milliseconds and no seconds
                seconds = row.get("seconds")
                if seconds is None and benchmark.valid(row.get("duration_ms")):
                    seconds = row["duration_ms"] / 1000
                gap = row.get("usage_gap")
                groups[owners[plan]].append({
                    "provider": provider if provider in PROVIDERS else "unknown",
                    "role": role if role in roles else "unknown",
                    "tier": row.get("tier") if row.get("tier") in _lib.MODEL_TIERS else None,
                    "asked_model": benchmark.label(row.get("asked_model")),
                    "observed_model": benchmark.label(row.get("observed_model") or row.get("model")),
                    "usage_gap": gap if gap in agent_report.USAGE_GAPS else None,
                    "tokens": tokens, "seconds": seconds,
                })
    except FileNotFoundError:
        pass
    return groups


def _usage(group):
    if not group:
        return None
    tokens = benchmark.measure(group, "tokens")
    seconds = benchmark.measure(group, "seconds")
    return {
        "runs": len(group),
        "tokens": tokens["sum"],
        "token_runs": len(group) - tokens["missing"],
        "seconds": seconds["sum"],
        "timed_runs": len(group) - seconds["missing"],
    }


def _reviews(problems, counts):
    starts = [record["ids"] for record in problems.records if record["type"] in ("step reviewed", "plan reviewed")]
    end = len(problems.rows)
    for fields, (_, target, number) in reversed(list(zip(starts, review_yield.reviews(problems)))):
        scope = "plan" if target == "plan" else "step"
        counts[scope + "_reviews"] += 1
        offset = fields if target == "plan" else fields[1:]
        if offset and offset[0].isdigit():
            start = int(offset[0])
            found = any(row["Step"] == target for row in problems.rows[start:end])
            end = start
        else:
            found = any(row["Step"] == target and row["Round"] == number for row in problems.rows[:end])
        counts[scope + "_with_findings"] += found
    counts["important_fixed"] += sum(
        row["Severity"] == "Important" and review_yield.outcome(row) == "fixed" for row in problems.rows
    )


def _summary(milestone, plans, runs, events):
    closed = milestone["meta"]["closed"]
    if closed == "" and not milestone["archived"]:
        closed = _lib.today()
    try:
        valid = date.fromisoformat(closed).isoformat() == closed
    except (TypeError, ValueError):
        valid = False
    if not valid:
        _lib.fail(f"{milestone['rel']}: closed must be a date in YYYY-MM-DD format")
    prefix = f"# {milestone['id']} "
    title = next((line[len(prefix):].strip() for line in milestone["text"].splitlines() if line.startswith(prefix)), "")
    counts = Counter()
    bugs = set()
    records = []
    for plan in plans:
        counts["steps"] += sum(row["State"] == "complete" for row in plan["progress"])
        if plan["field"] == "bugs":
            bugs.update(set(plan["ids"]).intersection(plan["meta"]["done"]))
        problems = _lib.Problems(plan)
        _reviews(problems, counts)
        records.append((plan, problems))
    groups = defaultdict(list)
    for run in runs:
        groups[tuple(run[key] or "" for key in GROUP)].append(run)
    agents = []
    for key, group in sorted(groups.items()):
        gaps = Counter(run["usage_gap"] for run in group if run["usage_gap"] and run["tokens"] is None)
        agents.append({**{name: value or None for name, value in zip(GROUP, key)}, **_usage(group),
                       "usage_gap": gaps.most_common(1)[0][0] if gaps else None})
    return {
        "schema": 1,
        "id": milestone["id"],
        "title": title or milestone["name"],
        "closed": closed,
        "features": sum(row["State"] == "done" for row in milestone["features"]),
        "plans": len(plans),
        "steps": counts["steps"],
        "step_reviews": counts["step_reviews"],
        "step_with_findings": counts["step_with_findings"],
        "plan_reviews": counts["plan_reviews"],
        "plan_with_findings": counts["plan_with_findings"],
        "important_fixed": counts["important_fixed"],
        "bugs_fixed": len(bugs) if plans else None,
        "usage": _usage(runs),
        "delivery": delivery.summary(milestone, records, events, agents),
    }


def _summaries(milestones):
    plans = {milestone["id"]: [] for milestone in milestones}
    owners = {}
    unfinished = {}
    for folder in _lib.plan_dirs():
        if folder.parent.name != "archive" or folder.name.partition("-")[0] not in plans:
            continue
        plan = _lib.load_plan(folder)
        if plan["meta"]["status"] == "closed":
            owner = plan["meta"]["milestone"]
            plans[owner].append(plan)
            owners[plan["id"]] = owner
            unfinished[plan["id"]] = {row["Step"] for row in plan["progress"] if row["State"] != "complete"}
    runs = _runs(owners, unfinished)
    events = defaultdict(list)
    if owners:
        for event in measurements.events():
            if event["plan"] in owners:
                events[owners[event["plan"]]].append(event)
    return [_summary(m, plans[m["id"]], runs[m["id"]], events[m["id"]]) for m in milestones]


def snapshot(milestone):
    return _summaries([milestone])[0]


def history():
    archived = []
    for path in _lib.milestone_files():
        if path.parent.name == "archive":
            try:
                archived.append(_lib.load_milestone(path))
            except ValueError:
                _lib.fail(f"{_lib.rel(path)}: invalid milestone frontmatter")
    rows = _summaries([m for m in archived if m["meta"]["status"] == "closed"])
    return sorted(rows, key=lambda row: (row["closed"], row["id"]))
