import re
from collections import Counter, defaultdict
from copy import copy
from statistics import mean

from tools import _lib, review


DECISIONS = {
    "approved", "rejected", "edit approved", "step unblocked", "plan unblocked", "plan stopped",
    "text changed", "dependencies removed", "refactor added", "feature dropped", "feature changed", "bug dropped",
}


def _later_defects(milestone):
    identity = milestone["id"]
    ref = f"refs/tags/milestone/{identity}" if milestone["archived"] else "HEAD"
    path = "docs/milestones/" + milestone["path"].name
    status, history = _lib.run([
        "git", "log", "--first-parent", "--format=%H %s", f"--grep=^Bug reported: {identity} B", ref, "--", path,
    ])
    if status or not history:
        return None
    archives = {file.name[:4]: file.name for file in (_lib.MILESTONES / "archive").glob("M*.md")}
    bugs = set()
    for line in history.splitlines():
        match = re.fullmatch(rf"([0-9a-f]+) Bug reported: {identity} (B[0-9]{{2}})", line)
        if not match:
            continue
        commit, bug = match.groups()
        try:
            text = _lib.git("show", f"{commit}:{path}")
            rows = _lib.read_table(text, "Bugs", _lib.BUG_HEADER, path, _lib.OLD_BUG_HEADERS)
            feature = next((row["Feature"] for row in rows if row["ID"] == bug), "")
            owner, _, item = feature.partition("-")
            if owner == identity or owner not in archives or not re.fullmatch(r"F[0-9]{2}", item):
                continue
            previous = "docs/milestones/archive/" + archives[owner]
            text = _lib.git("show", f"{commit}:{previous}")
            features = _lib.read_table(text, "Features", _lib.FEATURE_HEADER, previous)
            if any(row["ID"] == item and row["State"] == "done" for row in features):
                bugs.add(bug)
        except _lib.Fail:
            continue
    return len(bugs) or None


def _rounds(problems, completed, totals):
    history = copy(problems)
    history.records = []
    for record in problems.records:
        history.records.append(record)
        action = record["type"]
        if action not in ("step reviewed", "plan reviewed"):
            continue
        target = "plan" if action == "plan reviewed" else record["ids"][0]
        if target == "plan" or target in completed:
            scope = action.split()[0]
            number = min(review.rounds(history, target), _lib.max_rounds())
            totals.setdefault((scope, number), Counter())
    for row in problems.rows:
        if row["Step"] == "plan" or row["Step"] in completed:
            scope = "plan" if row["Step"] == "plan" else "step"
            totals[scope, int(row["Round"])][row["Severity"]] += 1


def summary(milestone, records, events, agents):
    completed = {}
    attempts = []
    rounds = defaultdict(Counter)
    decisions = sum(record["type"] in DECISIONS for record in milestone["records"])
    for plan, problems in records:
        steps = {row["Step"]: row["Feature"] for row in plan["progress"] if row["State"] == "complete"}
        completed.update({(plan["id"], step): feature for step, feature in steps.items()})
        _rounds(problems, steps, rounds)
        decisions += sum(record["type"] in DECISIONS for record in problems.records)
        for step in steps:
            if problems.last(("step started",), step):
                attempts.append(problems.count_since("step reverted", (), step))

    starts = {}
    spans = {}
    contexts = []
    for event in events:
        key = event["plan"], event["step"]
        if key not in completed:
            continue
        if event["type"] == "context":
            contexts.append(event)
        elif event["type"] == "start":
            starts.setdefault(key, event["at"])
        elif event["type"] == "close" and key in starts and event["at"] >= starts[key]:
            spans.setdefault(key, (starts[key], event["at"]))
    steps = [end - start for start, end in spans.values()]
    features = []
    for row in milestone["features"]:
        if row["State"] != "done":
            continue
        keys = [key for key, feature in completed.items() if feature == row["ID"]]
        if keys and all(key in spans for key in keys):
            features.append(max(spans[key][1] for key in keys) - min(spans[key][0] for key in keys))
    return {
        "timed_steps": len(steps), "step_seconds": mean(steps) if steps else None,
        "timed_features": len(features), "feature_seconds": mean(features) if features else None,
        "attempted_steps": len(attempts), "first_pass": attempts.count(0) if attempts else None,
        "retries": sum(attempts) if attempts else None,
        "interventions": decisions if decisions or attempts else None,
        "later_defects": _later_defects(milestone),
        "context_reads": len(contexts),
        "selected_bytes": sum(event["selected"] for event in contexts) if contexts else None,
        "full_bytes": sum(event["full"] for event in contexts) if contexts else None,
        "rounds": [
            {"scope": scope, "round": number, "important": counts["Important"], "nit": counts["Nit"]}
            for (scope, number), counts in sorted(rounds.items())
        ],
        "agents": agents,
    }
