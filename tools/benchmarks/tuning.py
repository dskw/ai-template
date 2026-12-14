import datetime
import json

from tools import reports
from tools._lib import ROOT, fail, main, rel
from tools.benchmarks.trials import project_report

USAGE = "usage: python -m tools.benchmarks.tuning A.jsonl B.jsonl [A2.jsonl B2.jsonl ...] | selftest"
TEMPLATE = ROOT / "tools/benchmarks/tuning.html"
MARKER = "__TUNING_DATA__"


def next_steps(result):
    rounds = result["rounds"]
    sides = [pair[key] for pair in rounds for key in ("A", "B")]
    missing = {key for side in sides for key in side["missing"]}
    increases = {key for pair in rounds for key in pair["tradeoffs"]}
    candidate = rounds[0]["B"]
    steps = []
    if "verified" in missing or any(side["unverified"] for side in sides):
        steps.append("Complete every required check on both sides and record verification separately from the result.")
    if "escaped_defects" in missing or any(side["defects"] for side in sides):
        steps.append("Check both results independently for missed defects. Record zero only after a clean follow-up.")
    resources = sorted(missing - {"verified", "escaped_defects"})
    if resources:
        steps.append(f"Measure {', '.join(resources)} for each incomplete case across the entire session, including retries.")
    if any(side["failed"] for side in sides):
        steps.append("Investigate each failed case against the original acceptance checks. Retain all failures in the trial.")
    if any(case["delta"]["retries"] > 0 for pair in rounds for case in pair["pairs"].values()):
        steps.append("Trace the additional retries in B to their first failed attempts before testing another candidate.")
    delay, number, name = max((case["delta"]["elapsed_ms"], i, name)
                              for i, pair in enumerate(rounds, 1) for name, case in pair["pairs"].items())
    if delay >= 0:
        steps.append(f"Check queue time and repeated work for {name} in pair {number}. B gained no time there.")
    if "cost_usd" in increases and candidate["billing"] == "metered":
        steps.append("Check which calls raised the metered cost. Keep A until B avoids higher charges in every pair.")
    if increases:
        steps.append(f"Review increases in {', '.join(sorted(increases))} against usage limits and charges for each pair.")
    if any(side["unknown_optional"] for side in sides):
        steps.append("Leave unavailable measurements unknown. Check actual usage limits before drawing cost or quota conclusions.")
    if result["tasks"] < 5:
        steps.append("Choose at least five independent cases in advance. Run two fresh A/B pairs on that same set.")
    elif len(rounds) < 2:
        steps.append("Repeat the same cases and checkouts in fresh sessions. Reverse execution order and keep A as baseline.")
    if result["blocked"]:
        steps.append(f"Use fresh run labels. Change only {result['setting']} between A and B. Keep inputs and grading criteria identical.")
    else:
        steps.append("Confirm that each repeat used independent sessions. Review case results and timing variation with the user before any change.")
    if candidate["profile"] == "local":
        steps.append("Verify the pinned Strata model before each Pi trial. Run one worker at a time on that same model.")
    elif result["setting"] == "workers":
        steps.append("Check available slots across all batches. Run only independent tasks together within the provider limit.")
    elif result["setting"] == "model":
        steps.append("Verify the observed model and effort in the same provider. Check the required tier for each role.")
    steps.append("Preserve all mandatory reviews and security checks in both configurations.")
    return steps


def render(paths):
    result = project_report(paths)
    names = {task: f"Case {i}" for i, task in enumerate(result["rounds"][0]["pairs"], 1)}
    for pair in result["rounds"]:
        for side in (pair["A"], pair["B"]):
            del side["run"], side["controls"]
            for key in ("missing", "unknown_optional"):
                side[key] = {field: [names[task] for task in ids] for field, ids in side[key].items()}
            for key in ("unverified", "failed", "defects"):
                side[key] = [names[task] for task in side[key]]
        pair["pairs"] = {name: pair["pairs"][task] for task, name in names.items()}
        for case in pair["pairs"].values():
            del case["checkout"]
    if result["setting"] == "strategy" and not result["blocked"]:
        result["recommendation"] = ("Consider strategy B only for these tasks if it preserves every mandatory review and security check. "
                                    "Review the results and usage limits with the user before any change.")
    result["next_steps"] = next_steps(result)
    page = reports.load(TEMPLATE)
    if page.count(MARKER) != 1:
        fail(f"{rel(TEMPLATE)}: expected one {MARKER}")
    data = json.dumps(result, allow_nan=False).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    return page.replace(MARKER, data)


def run(args):
    if args == ["selftest"]:
        from tools.benchmarks import tuning_test

        return tuning_test.selftest()
    if args in (["--help"], ["-h"]):
        print(USAGE)
        return
    if len(args) < 2 or len(args) % 2:
        fail(USAGE)
    try:
        page = render([reports.checked(ROOT / name) for name in args])
        path = reports.REVIEWS / f"{datetime.datetime.now():%Y%m%d-%H%M}-Workflow-Tuning.html"
        reports.save(path, page, exclusive=True)
    except (OSError, UnicodeError) as error:
        fail(f"Cannot create workflow report: {error}")
    print(rel(path))


if __name__ == "__main__":
    main(run)
