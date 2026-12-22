"""Counts what each review type found in the archived plans: reviews per round, problems per severity and what
became of them, next to the bugs that the milestones fixed later."""

import json
from collections import Counter

from tools._lib import CAUSES, CHANGELOG, EVIDENCE_PROBLEM_HEADER, OLD_PROBLEM_HEADER, PLANS, PROBLEM_HEADER, TOPIC_PROBLEM_HEADER, Problems, main, max_rounds, milestone_logs, plans, read, read_table, worktree_path

REVIEW_TYPES = ("step review", "plan review")


def shown_rounds():
    """The rounds of the report: archived plans may have run more rounds than the current binding allows."""
    return max(max_rounds(), 3)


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
    """The reviews of a plan as (type, subject, round) from its records: each step and the plan count their rounds."""
    rounds = Counter()
    found = []
    for record in problems.records:
        if record["type"] == "step reviewed":
            subject = record["ids"][0]
            rounds[subject] += 1
            found.append(("step review", subject, str(min(rounds[subject], shown_rounds()))))
        elif record["type"] == "plan reviewed":
            rounds["plan"] += 1
            found.append(("plan review", "plan", str(min(rounds["plan"], shown_rounds()))))
    return found


def counts():
    held = Counter()
    posted = Counter()
    problems_found = Counter()
    for plan in plans():
        if not plan["archived"]:
            continue
        problems = Problems(plan)
        for review_type, subject, round_number in reviews(problems):
            held[(review_type, round_number)] += 1
            if any(row["Step"] == subject and row["Round"] == round_number for row in problems.rows):
                posted[(review_type, round_number)] += 1
        for row in problems.rows:
            review_type = "plan review" if row["Step"] == "plan" else "step review"
            problems_found[(review_type, row["Round"], row["Severity"], outcome(row))] += 1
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
    for review_type in REVIEW_TYPES:
        for round_number in map(str, range(1, shown_rounds() + 1)):
            def total(severity=None, result=None):
                return sum(
                    count
                    for (k, r, s, o), count in found.items()
                    if k == review_type and r == round_number and (severity is None or s == severity) and (result is None or o == result)
                )
            lines.append(
                f"| {review_type} | {round_number} | {held[(review_type, round_number)]} | {posted[(review_type, round_number)]} | "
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


def plan_problems(plan_id, label):
    """The problem rows and the step of each review round of one run of a plan. A parked run lies in its parked
    worktree. The run in progress lies in the worktree of the plan, and a merged plan in this work tree."""
    folders = [worktree_path(f"{plan_id}-{label}" if label else plan_id) / "docs" / "plans"] + ([] if label else [PLANS, PLANS / "archive"])
    for folder in folders:
        for path in sorted(folder.glob(f"{plan_id}-*/problems.md")):
            text = read(path)
            rows = read_table(text, "Problems", PROBLEM_HEADER, path.name, [OLD_PROBLEM_HEADER, TOPIC_PROBLEM_HEADER, EVIDENCE_PROBLEM_HEADER])
            return rows, [line.split()[3] for line in text.split("\n") if line.startswith("- step reviewed ") and len(line.split()) > 3]
    return [], []


def model_report(runs, found):
    """Two tables. The first one holds the runs, the tokens and the minutes of the model per run label, profile,
    agent, model and effort. The second one holds the steps per run label, profile, model and effort of the
    implementor, with their review rounds and their problems per severity and cause. A step counts for the first
    implementor run of it. `found` maps a plan id and a run label to the problem rows and the reviewed steps."""

    def key(row):
        profile = row.get("profile") or "-"
        if row.get("binding_profile"):
            profile += "/" + row["binding_profile"]
        return (row.get("provider") or "claude", row.get("run") or "-", profile, row.get("model") or "?", row.get("effort") or "?")

    def group_of(row):
        return (*key(row)[:3], row["agent"], *key(row)[3:])

    lines = ["| Provider | Run | Profile | Agent | Model | Effort | Runs | Tokens in | Tokens out | Cache read | Model minutes |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    for group in sorted({group_of(row) for row in runs}):
        own = [row for row in runs if group_of(row) == group]
        def total(name):
            if any(row.get(name) is None for row in own):
                return "?"
            value = sum(row[name] for row in own)
            if name == "input":
                value += sum(row.get("cache_write") or 0 for row in own)
            return value // 60 if name == "seconds" else value

        lines.append(f"| {' | '.join(group)} | {len(own)} | {total('input')} | {total('output')} | {total('cache_read')} | {total('seconds')} |")
    owner = {}
    for row in runs:
        if row["agent"] == "implementor" and row.get("plan") and row.get("step"):
            owner.setdefault((row["plan"], row.get("run") or "", row["step"].removesuffix("-fix")), key(row))
    lines += ["", "| Provider | Run | Profile | Implementor model | Effort | Steps | Review rounds | Important | Nit | " + " | ".join(CAUSES) + " |", "|---|---|---|---|---|---|---|---|---|" + "---|" * len(CAUSES)]
    for group in sorted(set(owner.values())):
        own = [place for place, value in owner.items() if value == group]
        rows = [row for plan, label, step in own for row in found.get((plan, label), ([], []))[0] if row["Step"] == step]
        rounds = sum(found.get((plan, label), ([], []))[1].count(step) for plan, label, step in own)
        causes = Counter(row.get("Cause", "") for row in rows)
        severity = Counter(row["Severity"] for row in rows)
        lines.append(f"| {' | '.join(group)} | {len(own)} | {rounds} | {severity['Important']} | {severity['Nit']} | " + " | ".join(str(causes[cause]) for cause in CAUSES) + " |")
    return "\n".join(lines)


def selftest():
    first = {"agent": "implementor", "plan": "M999-P001", "step": "S01", "run": "small", "profile": "small", "model": "small", "effort": "xhigh", "input": 10, "output": 5, "cache_read": 7, "cache_write": 2, "seconds": 120}
    runs = run_rows(
        "\n".join(
            [
                json.dumps(first),
                json.dumps({**first, "effort": "medium", "seconds": 60}),
                json.dumps({"agent": "implementor", "plan": "M999-P001", "step": "S01", "profile": "large", "model": "large", "effort": "", "input": 20, "output": 9, "seconds": 60}),
                json.dumps({"agent": "reviewer", "plan": "M999-P001", "step": "S01", "profile": "large", "model": "large", "effort": "medium", "input": 4, "output": 1, "seconds": 30}),
                "no json",
            ]
        )
    )
    problem = {"Step": "S01", "Severity": "Important", "Cause": "missing input"}
    found = {("M999-P001", "small"): ([problem, {"Step": "S02", "Severity": "Nit", "Cause": ""}], ["S01", "S01", "S02"]), ("M999-P001", ""): ([{"Step": "S01", "Severity": "Nit"}], ["S01"])}
    text = model_report(runs, found)
    cases = [
        ("a line without JSON is left out", len(runs) == 4),
        ("the runs of one label, profile, agent, model and effort add up", "| small | small | implementor | small | xhigh | 1 | 12 | 5 | 7 | 2 |" in text),
        ("a run without a label and an effort shows the marks", "| - | large | implementor | large | ? | 1 | 20 | 9 | ? | 1 |" in text),
        ("a step counts for its first implementor run, with the rounds and the causes of its run", "| small | small | small | xhigh | 1 | 2 | 1 | 0 | 1 | 0 | 0 | 0 | 0 | 0 |" in text),
        ("a later run of the same step on another effort counts no step", "| small | small | small | medium | 1 |" not in text.split("\n\n")[1]),
        ("the same step of another run counts for that run", "| - | large | large | ? | 1 | 1 | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 0 |" in text),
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
        runs = run_rows(read(log)) if log.exists() else []
        found = {(row["plan"], row.get("run") or ""): None for row in runs if row.get("plan")}
        print(model_report(runs, {key: plan_problems(*key) for key in found}))
        return None
    if args:
        raise SystemExit("usage: python -m tools.review_yield [models|selftest]")
    print(report())


if __name__ == "__main__":
    main(run)
