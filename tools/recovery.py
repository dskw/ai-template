import re

from tools import plan_close, project, review, step_close, test
from tools._lib import (
    max_rounds,
    Problems,
    RESEARCH_CHECK,
    ROOT,
    Fail,
    asked_review,
    find_step,
    git,
    git_ok,
    load_project,
    parse_check,
    problem_errors,
    progress_row,
    settled,
    subjects,
)
from tools.agent_report import active_runs
from tools.approve import created_commit


def evidence(plan, problems, step, dirty):
    step_id = step["Step"]
    check = step["Verification"]
    path = test.evidence_path(plan, step_id)
    name = f"{plan['rel']}/evidence/{path.name}"
    state = "missing" if not path.is_file() else "uncommitted" if name in dirty else "committed"
    print(f"verification: {check}, evidence {state} at {name}")
    parsed = parse_check(check)
    if not parsed:
        return "inspect the verification in plan.md"
    check_type, target = parsed
    if check_type == "MANUAL":
        return "follow step-manual for the check and its answer"
    try:
        runs = [run for run in test.evidence_runs(plan, step_id) if run["name"] == target]
    except ValueError:
        return "inspect the invalid evidence before continuing"
    if step_close.needs_failing_run(plan, step) and test.failing_run_error(plan, step_id, check_type, target):
        return "check the required failing run before the fix and the passing run after it"
    if not runs or runs[-1]["expect"] != "pass":
        return f'finish verification with python -m tools.test "{check}" --step {step_id}'
    if runs[-1]["code"]:
        return "inspect the failed verification and fix its cause"
    if (check_name := test.demand_target(check_type, target)) and not test.recorded_pass([problems], check_name)[0]:
        return "check the missing or stale on-demand pass"
    print("last matching run passed, check which changes it covers")
    return None


def review_inputs(plan, step_id, count, base, history, missing):
    subject = review.subject(plan, step_id or "plan")
    commits = [revision for revision, title in history if title == subject]
    if len(commits) < count:
        raise Fail("review commit missing")
    since = base if count == 1 else commits[1]
    names = git("diff", "--name-only", since, commits[0]).splitlines()
    tier = "deep" if not step_id and count == 1 else step_close.review_tier(names, step_close.code_folders(), count == 1)
    # the routing takes the tier of the record, so the hint prints that one when the record holds it
    tier = review.recorded_tier(Problems(plan), step_id or "plan") or tier
    path = f"{plan['rel']}/evidence" + (f"/{step_id}-test.txt" if step_id else "")
    scope = f"check security scope: python -m tools.security scope {base}" if "security" in missing else None
    print("\n".join(step_close.review_lines(tier, base, path, project.source_path(), scope) + asked_review(step_id or "plan", tier, scope="security review: yes" if "security" in missing else None)))


def step_action(plan, problems, step_id, dirty, history):
    step = find_step(plan, step_id)
    state = progress_row(plan, step_id)["State"]
    print(f"step {step_id}: {state}")
    pending = evidence(plan, problems, step, dirty)
    if state == "open":
        return f"step-run, start {step_id} before implementation"
    start = problems.last(("step started",), step_id)
    base = start["ids"][1] if start and len(start["ids"]) > 1 else ""
    if not re.fullmatch(r"[a-f0-9]{7,64}", base) or not git_ok("merge-base", "--is-ancestor", base, "HEAD"):
        return "inspect the missing or invalid step start in problems.md and Git history"
    since = base
    if problems.last(("step reverted",), step_id):
        since = next((rev for rev, title in history if title == f"Revert step {plan['id']} {step_id}"), None)
        if not since:
            return "inspect the step revert in Git history"
        print("step reverted, inspect the new attempt")
    revision = git("log", "--first-parent", "--no-merges", "-1", "--format=%h", f"{since}..HEAD", "--",
                   ":(exclude)docs/plans", ":(exclude)docs/milestones", ":(exclude)docs/memories", ":(exclude)docs/MEMORY.md")
    print(f"step started at {base}, latest commit outside plan records: {revision or 'none'}")
    if pending:
        print(f"verification pending: {pending}")
    decision = problems.last(("approved", "rejected"), step_id)
    if decision:
        print(f"last approval record: {decision['type']}, check for later changes")
    count = step_close.rounds(problems, step_id)
    if count:
        return review_action(plan, problems, step_id, count, base, history)
    if review.deferral(problems, step_id):
        if review.gate(plan, problems, step_id):
            return f"deferral no longer applies, run python -m tools.step_close review {step_id} --full"
        return "resume verification in step-run" if pending else f"continue step-run with python -m tools.step_close close {step_id}"
    print("step review has not started")
    if step["Verification"] == RESEARCH_CHECK:
        return "resume the research step with research-run"
    if not revision:
        return "inspect the step diff and finish implementation with step-run"
    return "resume verification in step-run" if pending else "check the implementation commit and evidence before review-step"


def review_action(plan, problems, target, count, base, history):
    active = review.current(plan, problems, target, history)
    label = "plan" if target == "plan" else "step"
    state = "started" if active.error() else "completed"
    print(f"{label} review round {count} {state}, review revision: {active.revision}")
    if active.stale(plan, problems):
        tool = "plan_close reviewed" if target == "plan" else f"step_close review {target}"
        return f"restart round {count} with python -m tools.{tool} for the current revision and scope"
    if active.error():
        review_inputs(plan, None if target == "plan" else target, count, base, history, active.missing())
        if active.unclaimed:
            print("imported without verdict: " + " ".join(active.unclaimed))
        for scope in active.missing():
            print(f"python -m tools.step_close complete-review {target} {count} {active.revision} {scope} <count>")
        return active.error() + ". Resume the same round before fixes"

    rows = step_close.step_rows(problems, target)
    unchecked = [row for row in rows if not settled(row) and row["Severity"] == "Important" and row["Answer"] and not row["Check"]]
    earlier = [row["ID"] for row in unchecked if int(row["Round"]) < count]
    if earlier:
        action = f"record the checks for {' '.join(earlier)} in round {count}"
    elif step_close.open_rows(problems, target):
        action = "reconcile fixes and answer the open problems"
    elif unchecked:
        action = "check the fixes in the next round" if count < max_rounds() else "resume the short check"
    elif any(not settled(row) and row["Check"].startswith("re-raised") for row in rows):
        action = "resolve the re-raised problems"
    elif problem_errors(rows, "", count):
        action = "check the answers and confirmations of carried problems"
    else:
        action = "continue step-run" if target != "plan" else "continue review-plan"
    return action


def close_action(plan, problems, history):
    count = plan_close.plan_rounds(problems)
    if count:
        print("Check tmp/logs and review reports for failed test names and the counts of tests run and tests available.")
        print("If results are missing, the main session can recover them on the current tree without opening another round.")
        runs, skipped = plan_close.plan_runs(plan, load_project())
        for args in runs:
            if not args or re.fullmatch(r"COMMAND [\w.-]+ passes", args[0]):
                print("  " + test.command_line("test", args))
            else:
                print("  inspect the command name in Verification before running it with tools.test")
        if skipped:
            print("Check the existing on-demand results in problems.md.")
        print("Keep earlier failures and identify any new results separately.")
        return review_action(plan, problems, "plan", count, created_commit(plan, history)[:12], history)
    last = problems.last(plan_close.BOUNDARIES)
    if last and last["type"] == "review passed":
        if not review.passed(plan, problems, history):
            return "the plan needs completed verdicts, run review-plan"
        return "plan review pass recorded, check later changes before the merge in plan-close"
    if review.deferred_lines(problems):
        return "plan-close, check sync, wiki and verification before the mandatory plan review"
    return "plan-close, check sync, wiki and verification before any required plan review"


def report(plan, problems, step_id, dirty):
    runs = active_runs(ROOT, builds=())
    history = subjects()
    changed = [name for name in dirty if not step_id or name != f"{plan['rel']}/evidence/{step_id}-test.txt"]
    print("worktree: " + (f"uncommitted changes ({len(dirty)}), inspect git status --short" if dirty else "clean"))
    for line in review.deferred_lines(problems):
        print(line)
    for label, rows in (
        ("unanswered problems", [row for row in problems.rows if not row["Answer"] and row["Severity"] != "Pre-existing"]),
        ("pre-existing for plan-close", [row for row in problems.rows if not row["Answer"] and row["Severity"] == "Pre-existing"]),
        ("re-raised problems", [row for row in problems.rows if not settled(row) and row["Check"].startswith("re-raised")]),
    ):
        if rows:
            print(f"{label}: " + " ".join(row["ID"] for row in rows))
    try:
        action = step_action(plan, problems, step_id, dirty, history) if step_id else close_action(plan, problems, history)
    except Fail as error:
        action = f"inspect the plan records and Git history ({error})"
    if plan["meta"]["status"] == "blocked":
        action = "ask the user about the block before continuing"
    if changed:
        action = "inspect and preserve uncommitted changes before continuing"
    if runs:
        action = "wait for the active run before continuing"
        print("\n".join(runs))
    print(f"resume: {action}")
