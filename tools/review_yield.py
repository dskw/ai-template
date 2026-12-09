"""Counts what each review kind found in the archived plans: reviews per round, problems per severity and what
became of them, next to the bugs that the milestones fixed later."""

import json
from collections import Counter

from tools._lib import CAUSES, CHANGELOG, Problems, main, milestone_logs, plans, read

KINDS = ("step review", "plan review")
ROUNDS = ("1", "2", "3")


def outcome(row):
    answer = row["Answer"]
    if answer.startswith(("fixed", "fix ")):
        return "fixed"
    if answer.startswith("closed wrong"):
        return "wrong"
    if answer.startswith("closed"):
        return "closed"
    if answer.startswith("bug"):
        return "bug"
    return "other" if answer else "open"


def reviews(problems):
    """The reviews of a plan as (kind, subject, round) from its records: each step and the plan count their rounds."""
    rounds = Counter()
    found = []
    for record in problems.records:
        if record["type"] == "step reviewed":
            subject = record["ids"][0]
            rounds[subject] += 1
            found.append(("step review", subject, str(min(rounds[subject], 3))))
        elif record["type"] == "plan reviewed":
            rounds["plan"] += 1
            found.append(("plan review", "plan", str(min(rounds["plan"], 3))))
    return found


def counts():
    held = Counter()
    posted = Counter()
    problems_found = Counter()
    for plan in plans():
        if not plan["archived"]:
            continue
        problems = Problems(plan)
        for kind, subject, round_number in reviews(problems):
            held[(kind, round_number)] += 1
            if any(row["Step"] == subject and row["Round"] == round_number for row in problems.rows):
                posted[(kind, round_number)] += 1
        for row in problems.rows:
            kind = "plan review" if row["Step"] == "plan" else "step review"
            problems_found[(kind, row["Round"], row["Severity"], outcome(row))] += 1
    return held, posted, problems_found


def fixed_bugs():
    """The bugs that each closed milestone fixed, from the changelog: bugs that no review prevented."""
    bugs = Counter()
    version = None
    for line in read(CHANGELOG).split("\n") if CHANGELOG.exists() else []:
        if line.startswith("# "):
            version = line[2:].split(" - ")[0]
        elif line.startswith("- Bugfix:") and version:
            bugs[version] += 1
    return bugs


def report():
    held, posted, found = counts()
    lines = [
        "| Review | Round | Reviews | With a problem | Important fixed | Nit fixed | Closed | Wrong | Bugs |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for kind in KINDS:
        for round_number in ROUNDS:
            def total(severity=None, result=None):
                return sum(
                    count
                    for (k, r, s, o), count in found.items()
                    if k == kind and r == round_number and (severity is None or s == severity) and (result is None or o == result)
                )
            lines.append(
                f"| {kind} | {round_number} | {held[(kind, round_number)]} | {posted[(kind, round_number)]} | "
                f"{total('Important', 'fixed')} | {total('Nit', 'fixed')} | {total(result='closed')} | "
                f"{total(result='wrong')} | {total(result='bug')} |"
            )
    topics = Counter()
    for plan in plans():
        if plan["archived"]:
            topics.update({row["Topic"].lower() for row in Problems(plan).rows if row["Severity"] == "Important" and row["Topic"]})
    if topics:
        lines += ["", "| Topic | Plans with an Important problem |", "|---|---|"]
        lines += [f"| {topic} | {count} |" for topic, count in sorted(topics.items(), key=lambda item: (-item[1], item[0]))]
    bugs = fixed_bugs()
    lines.append("")
    lines.append("Bugs fixed per version, found after the reviews: " + ", ".join(f"{v} {n}" for v, n in sorted(bugs.items())))
    return "\n".join(lines)


def run_rows(text):
    """The agent runs of the run log, one per line of JSON. A line that is no run is left out."""
    rows = []
    for line in text.split("\n"):
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict) and row.get("agent"):
            rows.append(row)
    return rows


def model_report(runs, found):
    """Two tables: the runs, the tokens and the minutes per agent, model and effort, and per model and effort of the
    implementor the steps with their review rounds and their problems per severity and cause. `found` maps a plan id
    to its problem rows and its record lines."""
    key = lambda row: (row.get("model") or "?", row.get("effort") or "?")
    lines = ["| Agent | Model | Effort | Runs | Tokens in | Tokens out | Cache read | Minutes |", "|---|---|---|---|---|---|---|---|"]
    groups = sorted({(row["agent"], *key(row)) for row in runs})
    for group in groups:
        own = [row for row in runs if (row["agent"], *key(row)) == group]
        total = lambda name: sum(int(row.get(name) or 0) for row in own)
        lines.append(f"| {' | '.join(group)} | {len(own)} | {total('input') + total('cache_write')} | {total('output')} | {total('cache_read')} | {total('seconds') // 60} |")
    steps = {}
    for row in runs:
        if row["agent"] == "implementor" and row.get("plan") and row.get("step"):
            steps.setdefault(key(row), set()).add((row["plan"], row["step"].removesuffix("-fix")))
    lines += ["", "| Implementor model | Effort | Steps | Review rounds | Important | Nit | " + " | ".join(CAUSES) + " |", "|---|---|---|---|---|---|" + "---|" * len(CAUSES)]
    for group, own in sorted(steps.items()):
        rows = [row for plan, step in own for row in found.get(plan, ([], []))[0] if row["Step"] == step]
        rounds = sum(1 for plan, step in own for record in found.get(plan, ([], []))[1] if record["type"] == "step reviewed" and record["ids"][:1] == [step])
        causes = Counter(row.get("Cause", "") for row in rows)
        severity = Counter(row["Severity"] for row in rows)
        lines.append(f"| {group[0]} | {group[1]} | {len(own)} | {rounds} | {severity['Important']} | {severity['Nit']} | " + " | ".join(str(causes[cause]) for cause in CAUSES) + " |")
    return "\n".join(lines)


def selftest():
    runs = run_rows(
        "\n".join(
            [
                json.dumps({"agent": "implementor", "plan": "M999-P001", "step": "S01", "model": "small", "effort": "high", "input": 10, "output": 5, "cache_read": 7, "cache_write": 2, "seconds": 120}),
                json.dumps({"agent": "implementor", "plan": "M999-P001", "step": "S02", "model": "large", "effort": "", "input": 20, "output": 9, "seconds": 60}),
                json.dumps({"agent": "reviewer", "plan": "M999-P001", "step": "S01", "model": "large", "effort": "medium", "input": 4, "output": 1, "seconds": 30}),
                "no json",
            ]
        )
    )
    problem = {"Step": "S01", "Severity": "Important", "Cause": "missing input"}
    records = [{"type": "step reviewed", "ids": ["S01"]}, {"type": "step reviewed", "ids": ["S01"]}, {"type": "step reviewed", "ids": ["S02"]}]
    text = model_report(runs, {"M999-P001": ([problem, {"Step": "S02", "Severity": "Nit", "Cause": ""}], records)})
    cases = [
        ("a line without JSON is left out", len(runs) == 3),
        ("the runs of one agent, model and effort add up", "| implementor | small | high | 1 | 12 | 5 | 7 | 2 |" in text),
        ("a run without an effort shows a question mark", "| implementor | large | ? | 1 | 20 | 9 | 0 | 1 |" in text),
        ("the steps of a model count their rounds, problems and causes", "| small | high | 1 | 2 | 1 | 0 | 1 | 0 | 0 | 0 | 0 | 0 |" in text),
        ("a step of another model counts for that model", "| large | ? | 1 | 1 | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 0 |" in text),
    ]
    failures = [title for title, passed in cases if not passed]
    if failures:
        raise SystemExit("review_yield selftest failed:\n" + "\n".join(failures))
    print(f"review_yield selftest passed: {len(cases)} checks")


def run(args):
    if args == ["selftest"]:
        return selftest()
    if args == ["models"]:
        log = milestone_logs() / "agent-runs.jsonl"
        found = {plan["id"]: (Problems(plan).rows, Problems(plan).records) for plan in plans()}
        print(model_report(run_rows(read(log)) if log.exists() else [], found))
        return None
    if args:
        raise SystemExit("usage: python -m tools.review_yield [models|selftest]")
    print(report())


if __name__ == "__main__":
    main(run)
