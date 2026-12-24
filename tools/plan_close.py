import collections
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

from tools import licenses, memory_lint, progress, review, security, test
from tools.review import BOUNDARIES
from tools._lib import (
    max_rounds,
    PARK_BRANCH,
    PLANS,
    RECORD_WORDS,
    TOOL_COMMIT,
    Problems,
    active_plans,
    add_milestone_record,
    all_steps,
    approval_errors,
    close_setup_errors,
    dropped_ids,
    ask,
    asked_review,
    branch,
    changed_since,
    plan_changes,
    clean_tree,
    commit,
    dirty_files,
    extension_rows,
    manual_pass,
    fail,
    git,
    git_dir,
    git_ok,
    has_commit,
    in_worktree,
    load_plan,
    load_project,
    main,
    main_root,
    merging,
    milestone_logs,
    missing_command,
    milestone_branch,
    milestones,
    open_important,
    open_milestone,
    open_steps,
    parse_check,
    plan_branch,
    plans,
    further_round,
    problem_errors,
    read,
    rel,
    require_branch,
    require_main,
    require_plan,
    require_worktree,
    run as shell,
    save_milestone,
    save_plan,
    stop_package,
    stopped_ids,
    subjects,
    take_option,
    today,
    tool,
    tool_git,
    unclean,
    user_reason,
    words,
    worktree_path,
    write,
)
from tools.approve import close_base, created_commit
from tools.project import source_path
from tools.step_close import DOCUMENT_FIXES, code_folders, documents_only, review_lines, review_tier
from tools.milestone_create import section

PLAN_HINT = "add a fix step with python -m tools.step_close add-fix <problem> <step>"
FEATURE_EXTENSIONS = ("feature", "refactor")
SYNC = [sys.executable, "-m", "tools.plan_close", "sync"]


def worktree_context(branch_check=True):
    """The plan of this worktree with its milestone and problems. The plan review and its records run here."""
    require_worktree()
    plan = require_plan()
    milestone = open_milestone()
    if not milestone or milestone["id"] != plan["meta"]["milestone"]:
        fail(f"the milestone of plan {plan['id']} is not open")
    if branch_check:
        require_branch()
    return plan, milestone, Problems(plan)


def context():
    """The plan in close in the main repository, after its merge."""
    require_main()
    plan = require_plan()
    milestone = open_milestone()
    if not milestone or milestone["id"] != plan["meta"]["milestone"]:
        fail(f"the milestone of plan {plan['id']} is not open")
    require_branch()
    return plan, milestone, Problems(plan)


def target_row(plan, milestone, item):
    table = milestone["features"] if plan["field"] == "features" else milestone["bugs"]
    return next((row for row in table if row["ID"] == item), None)


def unbound(acceptance, item):
    """Whether the acceptance names a command without a binding. It prints the failure: the check fails, and the
    feature stays in progress."""
    name = missing_command(acceptance)
    if name:
        print(
            f"{item} {acceptance}: fail, the command {name} has no binding in [commands] of tools/project.toml."
            " The feature stays in progress. Run project-update to add the binding"
        )
    return bool(name)


def passes(acceptance, item, problems):
    check_type, name = parse_check(acceptance)
    if check_type == "MANUAL":
        record = problems.last(("manual passed", "manual failed"), item)
        return bool(record) and record["type"] == "manual passed"
    if target := test.demand_target(check_type, name):
        passed, note = test.recorded_pass([problems], target)
        if not passed:
            print(f"{item} {acceptance}: {note}, run python -m tools.plan_close check {item}")
        return passed
    if unbound(acceptance, item):
        return False
    passed, note = run_check(problems, check_type, name)
    if note:
        print(f"{item} {acceptance}:{note}")
    return passed


def run_check(problems, check_type, name):
    """Whether a test or a command passes, and the note of the recorded pass that stands in for its run."""
    note = test.accepted_pass(problems, check_type, name)
    return (True, f"\n{note}") if note else (test.execute(check_type, name)[0] == 0, "")


def demand_check(plan, problems, args):
    for check_type, name in demand_lines(plan):
        if args and name not in args:
            continue
        passed, note = test.on_demand_check([problems], problems, "verification", name, check_type)
        print(f"verification {check_type} {name}: {'pass' if passed else 'fail'}\n{note}")


def worktree_check(args):
    plan, _, problems = worktree_context()
    if not demand_lines(plan):
        fail("in the worktree, check runs only the on-demand lines of the plan verification, and this plan has none")
    demand_check(plan, problems, args)
    problems.save()
    commit(f"On demand check recorded: {plan['id']}", [problems.path], verify=False)
    return 0


def check(args, answer, by=None):
    if in_worktree():
        return worktree_check(args)
    plan, milestone, problems = context()
    code = 0
    for item in plan["ids"]:
        row = target_row(plan, milestone, item)
        if not row or row.get("State") == "dropped" or (args and item not in args):
            continue
        check_type, name = parse_check(row["Acceptance"])
        source = " (checked by the agent on request of the user)" if by == "agent" else ""
        if check_type == "MANUAL":
            passed, note = manual_result(problems, name, f"Manual check {name} for {item}: did it pass?", answer, f"{item} MANUAL {name}", item)
            if passed is None:
                code = 1
                continue
            source = note or source
            problems.record("manual passed" if passed else "manual failed", item, name, git("rev-parse", "--short=12", "HEAD"))
        elif unbound(row["Acceptance"], item):
            continue
        elif target := test.demand_target(check_type, name):
            passed, note = test.on_demand_check([problems], problems, item, target, check_type)
            source = f"\n{note}"
        else:
            passed, note = run_check(problems, check_type, name)
            source = note or source
        print(f"{item} {row['Acceptance']}: {'pass' if passed else 'fail'}{source}")
    for name in manual_lines(plan, milestone):
        if args and name not in args:
            continue
        passed, note = manual_result(problems, name, f"Manual check {name} of the plan verification: did it pass?", answer, f"verification MANUAL {name}", name)
        if passed is None:
            code = 1
            continue
        problems.record("plan manual passed" if passed else "plan manual failed", name, git("rev-parse", "--short=12", "HEAD"))
        source = note or (" (checked by the agent on request of the user)" if by == "agent" else "")
        print(f"verification MANUAL {name}: {'pass' if passed else 'fail'}{source}")
    demand_check(plan, problems, args)
    problems.save()
    commit(f"Manual check recorded: {plan['id']}", [problems.path], verify=False)
    return code


def manual_result(problems, name, question, answer, label, target):
    """The result of a manual check of the plan close and a note on its source. Without `--answer`, an earlier pass
    holds while no product file changed since its commit. None means that the user has to answer."""
    record, changed = manual_pass([problems], name, answer)
    if answer is not None:
        return ask(question, answer), ""
    if record and not changed:
        return True, f" (the pass at {record['ids'][-1]} holds, no product file changed since)"
    stale = f". The pass at {record['ids'][-1]} no longer holds, these files changed since: {' '.join(changed)}" if record else ""
    print(f"{label}: ask the user, then run python -m tools.plan_close check {target} --answer yes|no{stale}")
    return None, ""


def manual_lines(plan, milestone):
    """The names of the manual lines of the plan verification that are no acceptance of an item of the plan. The
    check of the item records the acceptance. A line that only the steps of dropped items verify asks no check."""
    rows = {item: row for item in plan["ids"] if (row := target_row(plan, milestone, item))}
    acceptances = {row["Acceptance"] for row in rows.values()}
    gone = {item for item in plan["ids"] if item not in rows or rows[item].get("State") == "dropped"}
    names = []
    for check_type, name in plan_checks(plan):
        if check_type != "MANUAL" or f"MANUAL {name}" in acceptances or name in names:
            continue
        owners = {step["Feature"] for step in all_steps(plan) if step["Verification"] == f"MANUAL {name}"}
        if owners and owners <= gone:
            continue
        names.append(name)
    return names


def manual_line_errors(plan, milestone, problems):
    errors = []
    for name in manual_lines(plan, milestone):
        record = problems.last(("plan manual passed", "plan manual failed"), name)
        if not record or record["type"] != "plan manual passed":
            errors.append(f"the manual line {name} of the plan verification has no passed record, run python -m tools.plan_close check {name}")
    return errors


def bug_evidence_error(plan, bug_id, check_type, name, acceptance):
    """The error of a bug whose fix step shows no failing run of its acceptance check before a passing run, or None."""
    if check_type not in test.MUST_FAIL_TYPES:
        return None
    step = next((step for step in plan["steps"] if step["Feature"] == bug_id and step["Verification"] == acceptance), None)
    if step is None:
        return f"no step of the plan verifies '{acceptance}'"
    return test.failing_run_error(plan, step["Step"], check_type, name)


def verify_bug(bug_id):
    plan, milestone, problems = context()
    row = target_row(plan, milestone, bug_id)
    if plan["field"] != "bugs" or bug_id not in plan["ids"] or not row:
        fail(f"{bug_id} is not an open bug of the fix plan {plan['id']}")
    check_type, name = parse_check(row["Acceptance"])
    verified = passes(row["Acceptance"], bug_id, problems)
    if not verified:
        print(f"{bug_id}: the acceptance check '{row['Acceptance']}' does not pass")
    elif error := bug_evidence_error(plan, bug_id, check_type, name, row["Acceptance"]):
        verified = False
        print(f"{bug_id}: {error}")
    if not verified:
        return 1
    problems.record("bug verified", bug_id)
    problems.save()
    commit(f"Bug verified: {plan['id']} {bug_id}", [problems.path], verify=False)
    print(f"bug verified {bug_id}")


def repeated_topics(rows_by_plan):
    """Each topic that three plans or more hold as an Important problem, with those plans."""
    topics = collections.defaultdict(set)
    for plan_id, rows in rows_by_plan.items():
        for row in rows:
            if row["Severity"] == "Important" and row["Topic"] and not row["Answer"].startswith("closed immaterial "):
                topics[row["Topic"].lower()].add(plan_id)
    return {topic: ids for topic, ids in topics.items() if len(ids) >= 3}


def closed_rules(rows):
    """Each rule id that rows closed as wrong or intentional twice or more with a confirmed check."""
    closed = collections.Counter(
        row["Rule"] for row in rows if re.match(r"closed (wrong|intentional) ", row["Answer"]) and row["Check"] == "confirmed"
    )
    return sorted(rule for rule, count in closed.items() if count >= 2)


def tuning_cases():
    """A topic of two plans prints no line, a topic of three plans prints one. A rule id closed and confirmed twice
    prints a line, a rule id closed once, unconfirmed or fixed prints none."""
    rows = lambda topic, answer="": [{"Severity": "Important", "Topic": topic, "Answer": answer}]
    found = repeated_topics({"P1": rows("Lock"), "P2": rows("lock"), "P3": rows("cache"), "P4": rows("Cache"), "P5": rows("cache") + rows("lock", "closed immaterial same result")})
    errors = [] if found == {"cache": {"P3", "P4", "P5"}} else [f"the repeated topics are {found}"]
    row = lambda rule, answer, check: {"Rule": rule, "Answer": answer, "Check": check}
    closed = closed_rules([
        row("R1", "closed wrong no case", "confirmed"),
        row("R1", "closed intentional by design", "confirmed"),
        row("R2", "closed wrong no case", "confirmed"),
        row("R2", "closed wrong no case", "disproved"),
        row("R3", "fixed abc123", "confirmed"),
        row("R3", "fixed def456", "confirmed"),
    ])
    errors += [] if closed == ["R1"] else [f"the closed rule ids are {closed}"]
    return errors, 4


def tuning():
    plan, milestone, problems = context()
    active = [other for other in plans() if other["meta"]["status"] != "draft"]
    rows = {other["id"]: Problems(other).rows for other in active if other["meta"]["milestone"] == milestone["id"]}
    lines = [
        f"tune topic {topic}: Important in {' '.join(sorted(ids))}. First decide: a rule on how to work, or a coupling of two systems. Only a coupling can become a dependency row. Then weigh a change of a present rule, a review pattern or a research on the cause"
        for topic, ids in sorted(repeated_topics(rows).items())
    ]
    for rule in closed_rules([row for other in active for row in Problems(other).rows]):
        lines.append(f"tune {rule}: closed as wrong or intentional twice and confirmed. Remove the pattern, or add the intent to a rule")
    if plan["field"] == "bugs":
        states = {f"{m['id']}-{row['ID']}": row["State"] for m in milestones() for row in m["features"]}
        for row in milestone["bugs"]:
            feature = row["Feature"] if "-" in row["Feature"] else f"{milestone['id']}-{row['Feature']}"
            if row["ID"] in plan["ids"] and row["Source"] == "user" and states.get(feature) == "done":
                lines.append(f"tune {row['ID']}: add one review pattern that describes the failure '{row['Bug']}'")
    if lines:
        lines.append("A project topic gets a line in docs/rulesets/PROJECT_RULES.md with the approval of the user. For a general topic, use setup-finding.")
    print("\n".join(lines))
    problems.record("tuning done")
    problems.save()
    commit(f"Tuning done: {plan['id']}", [problems.path], verify=False)


def plan_rows(problems):
    return [row for row in problems.rows if row["Step"] == "plan"]


def step_problem_rows(problems):
    """The rows of the steps: their rounds are over, so each one needs its answer and its check."""
    return [row for row in problems.rows if row["Step"] != "plan"]


def plan_rounds(problems):
    return problems.count_since("plan reviewed", BOUNDARIES)


def plan_problem_errors(problems):
    errors = problem_errors(plan_rows(problems), PLAN_HINT, plan_rounds(problems))
    return errors + problem_errors(step_problem_rows(problems), PLAN_HINT, max_rounds())


def open_plan_important(problems):
    held = plan_rounds(problems)
    return open_important(plan_rows(problems), held) + open_important(step_problem_rows(problems), max_rounds())


def sync():
    """Merges the milestone branch into the plan branch of this worktree, so the plan holds the work of the plans
    that closed before it. A merge with a conflict stops; the next call commits the resolved merge."""
    plan, milestone, problems = worktree_context(branch_check=False)
    target = milestone_branch(milestone)
    if merging():
        if git("diff", "--name-only", "--diff-filter=U"):
            fail("the merge has files with a conflict, resolve them and run git add")
        if unstaged := git("diff", "--name-only"):
            fail(f"The merge has unstaged changes in:\n{unstaged}\nCheck the changes and stage the intended resolution before running sync again.")
        withdraw(plan)
        tool_git("commit", "-m", f"Plan synced with conflicts: {plan['id']}")
        print(f"Plan synced with conflicts: {plan['id']}. The plan needs a plan review of this state")
        return
    require_branch()
    if not clean_tree():
        fail(unclean())
    if git_ok("merge-base", "--is-ancestor", target, "HEAD"):
        print(f"plan {plan['id']} holds the tip of {target}")
        return
    code, output = shell(["git", "merge", "--no-ff", "--no-commit", target])
    conflicts = git("diff", "--name-only", "--diff-filter=U").splitlines()
    if conflicts:
        fail("merge conflict in:\n" + "\n".join(conflicts) + "\nResolve the files and run git add. Then run the same command again")
    if code != 0:
        fail(f"git merge failed:\n{output}")
    withdraw(plan)
    tool_git("commit", "--no-verify", "-m", f"Plan synced: {plan['id']}")
    print(f"Plan synced: {plan['id']}")


def withdraw(plan):
    """Records each bug of a fix plan that left the Bugs table of the merged milestone file without a fix."""
    if plan["field"] != "bugs":
        return
    plan, milestone = require_plan(), open_milestone()
    problems = Problems(plan)
    known = {row["ID"] for row in milestone["bugs"]} | set(plan["meta"]["done"]) | progress.withdrawn(plan)
    for item in plan["ids"]:
        if item not in known:
            problems.record("bug verified withdrawn", item)
    problems.save()
    git("add", "--", rel(problems.path))


def review_bases(plan, history):
    base = created_commit(plan, history)[:12]
    last = next((revision for revision, subject in history if subject == f"Plan reviewed: {plan['id']}"), None)
    return base, last


def reviewed():
    plan, milestone, problems = worktree_context()
    if open_steps(plan, milestone, problems):
        fail("steps are not complete: " + " ".join(open_steps(plan, milestone, problems)))
    count, restart = review.prepare(plan, problems, "plan")
    if not restart and count >= max_rounds():
        fail(f"the round cap is {max_rounds()}: record the pass, or {PLAN_HINT}")
    if not restart and count and not further_round(plan_rows(problems), count):
        fail(f"round {count} posted no Important problem and re-raised no problem: answer the problems, then record the pass")
    base, last = review_bases(plan, subjects())
    if not restart and count and last and documents_only(plan_changes(last), code_folders()):
        fail(DOCUMENT_FIXES)
    if count == 0:
        # the whole suite and the commands of the plan run once before the review, so a broken test shows up before the merge
        project = load_project()
        runs, skipped = plan_runs(plan, project)
        failed, outputs, before = False, [], problems.text
        for args in runs:
            check_type, name = ("COMMAND", args[0].split()[1]) if args else ("SUITE", "")
            if note := test.accepted_pass(problems, check_type, name):
                print(note)
                continue
            code, output = test.execute(check_type, name, record=(problems, "plan"))
            outputs.append(output)
            if code != 0:
                failed = True
                print(f"{repr(args[0]) if args else 'the whole suite'} fails:\n{output}")
        if problems.text != before:
            test.commit_records(problems, plan["id"])
        for line, (_, name) in zip(skipped, demand_lines(plan, project)):
            print(line)
            print(test.recorded_pass([problems], name)[1])
        print(test.count_line(outputs, plan, test.accepted_tests(problems)))
        if failed:
            print("name each failing test in the task of the plan review")
    scope = security.scope(base, security.plan_mode(plan) == "skip") if not count or restart else None
    inputs = review_inputs(plan, count, base, last, changed_since, scope, source_path())
    tier = inputs[0].removeprefix("tier: ")
    if restart:
        tier = review.restart_tier(problems, "plan", tier)
        inputs[0] = f"tier: {tier}"
    review.begin(plan, problems, "plan", count + 1, scope, restart, tier=tier)
    print(f"plan review round {count + 1}")
    print("\n".join([*inputs, *asked_review("plan", tier, scope=scope), *review.deferred_lines(problems)]))


def review_inputs(plan, count, base, last, changed, scope, sources, folders=None):
    """The inputs of the reviewer for round `count + 1` of the plan review. Round 1 runs on deep and adds
    the security scope of the start commit. A later round takes the tier of the files that
    `changed` gives since the last round, against `folders` or the bound code folders."""
    evidence = rel(plan["dir"] / "evidence")
    if count == 0:
        return review_lines("deep", base, evidence, sources, scope)
    return review_lines(review_tier(changed(last or base), code_folders() if folders is None else folders, False), base, evidence, sources, scope)


def review_passed():
    plan, milestone, problems = worktree_context()
    subject = f"Review passed: {plan['id']}"
    history = subjects()
    if history[0][1] == subject and clean_tree():
        if review.passed(plan, problems, history):
            print(subject)
            return
        fail("the plan needs a review with completed verdicts, run review-plan")
    errors = [f"step {step_id} is not complete" for step_id in open_steps(plan, milestone, problems)]
    errors += review.gate(plan, problems, "plan")
    errors += plan_problem_errors(problems)
    errors += test.demand_errors([problems], [name for _, name in demand_lines(plan)], "python -m tools.plan_close check")
    dirty = [name for name in dirty_files() if name != problems.rel]
    if dirty:
        errors.append("commit these changes before the review pass: " + " ".join(dirty))
    if errors:
        fail("review pass:\n" + "\n".join(errors))
    problems.record("review passed", git("rev-parse", "--short=12", "HEAD"), review.current(plan, problems, "plan", history).revision)
    review.save(problems, subject, verify=True)
    print(subject)


def roots():
    project = load_project()
    return tuple(root.rstrip("/") + "/" for entry in project.get("language", []) for root in entry["source"] + entry["tests"])


def review_errors(plan, name, problems):
    """The errors of the review state of a plan branch that changed a source or test file: its newest own commit is
    the review pass. Only a merge of the milestone branch without a conflict can follow it."""
    subject = f"Review passed: {plan['id']}"
    synced = f"Plan synced: {plan['id']}"
    history = [line.split("\t", 1) for line in git("log", "--first-parent", "--format=%H%x09%s", f"HEAD..{name}").splitlines()]
    for commit_hash, found in history:
        if found == synced:
            continue
        if found != subject:
            break
        record = problems.last(("review passed",))
        parent = git("rev-parse", f"{commit_hash}~1")
        names = git("diff", "--name-only", f"{commit_hash}~1", commit_hash).splitlines()
        if review.passed(plan, problems, history) and parent.startswith(record["ids"][0]) and names == [problems.rel]:
            return []
        break
    return [f"the plan changed after its review: run review-plan in {worktree_path(plan['id'])}"]


def merge(plan_id):
    """Brings a reviewed plan from its branch to the milestone branch as one commit. The tag keeps its commits."""
    require_main()
    milestone = open_milestone()
    if not milestone:
        fail("no open milestone")
    require_branch()
    subject = f"Plan merged: {plan_id}"
    if has_commit(subject):
        print(subject)
        return
    plan = next((p for p in active_plans() if p["id"] == plan_id), None)
    if not plan:
        fail(f"{plan_id} is no active plan")
    closing = [p["id"] for p in active_plans() if has_commit(f"Plan merged: {p['id']}")]
    if closing:
        fail(f"plan {closing[0]} is in close. Close it first")
    name, path = plan_branch(plan_id), worktree_path(plan_id)
    marker = git_dir() / "PLAN_MERGE"
    if marker.exists():
        # an interrupted merge left the staged squash behind
        shell(["git", "reset", "--hard", "HEAD"])
        marker.unlink()
    if not clean_tree():
        fail(unclean("the work tree of the main repository"))
    errors, passed = [], []
    if path.exists() and shell(["git", "status", "--porcelain"], cwd=path)[1].strip():
        errors.append(unclean(f"the worktree {path}", path))
    if not errors:
        output, errors = catch_up(path, name, branch())
        if output:
            print(output)
    if errors:
        fail("plan merge:\n" + "\n".join(errors))
    # the plan branch holds the tip of the milestone branch, so this diff holds the own changes of the plan only
    changed = git("diff", "--name-only", "HEAD", name).splitlines()
    # the squash puts the state of the plan branch into this work tree; the checks run on it before the commit
    write(marker, plan_id + "\n")
    code, output = shell(["git", "merge", "--squash", name])
    if code == 0:
        plan = load_plan(plan["dir"])
        problems = Problems(plan)
        errors += [f"step {step_id} is not complete" for step_id in open_steps(plan, milestone, problems)]
        errors += plan_problem_errors(problems)
        found, owed, missing = security_state(plan, problems, "HEAD", name)
        errors += missing
        if not errors and (plan_rounds(problems) or review.deferred_lines(problems) or owed or any(item.startswith(roots()) for item in changed)):
            errors += review_errors(plan, name, problems)
        if not errors and found and not owed:
            target = open_milestone()
            add_milestone_record(target, security.SKIPPED, *security.skipped_ids(plan["id"], found))
            save_milestone(target)
        if not errors:
            errors, passed = merged_tree_errors(plan)
    if code != 0 or errors:
        shell(["git", "reset", "--hard", "HEAD"])
        marker.unlink()
        hint = f"\nFix it in {path}: a failing test goes into the task of the plan review"
        fail(f"git merge failed:\n{output}" if code != 0 else "plan merge:\n" + "\n".join(errors) + hint)
    marker.unlink()
    if not git_ok("rev-parse", "--verify", "--quiet", f"refs/tags/closed/{plan_id}"):
        git("tag", f"closed/{plan_id}", name)
    tool_git("commit", "--no-verify", "-m", subject)
    print(subject)
    record_merge_runs(plan, passed)
    reasons = [match.group(1) for row in problems.rows if (match := re.match(r"user drop (\S.*)$", row["Answer"]))]
    for item in sorted(dropped_ids(problems)):
        target = target_row(plan, open_milestone(), item)
        reason = reasons[0] if reasons else "dropped in the plan review"
        if plan["field"] == "features" and target and target["State"] in ("open", "in progress"):
            progress.drop_feature(item, reason)
        elif plan["field"] == "bugs" and target:
            progress.drop_bug(item, reason)


def security_state(plan, problems, start, end):
    """The security state of the real diff of a plan: the touched boundaries, whether they need a security verdict of
    the plan review under `security.owed`, and the errors of a missing verdict."""
    table = security.project_binding()
    found = security.range_touched(table, security.extensions(), start, end) if security.bound(table) else []
    mode = security.plan_mode(plan)
    errors = security.verdict_errors(table, found, mode, review.security_reviewed(problems), worktree_path(plan["id"]))
    return found, bool(security.owed(table, found, mode)), errors


def catch_up(path, name, target, cwd=None, command=SYNC):
    """Runs the sync in the worktree of the plan when the plan branch lacks the tip of the milestone branch. Returns
    the output of the sync, or None without a sync, and the errors. A sync with a conflict stops the merge."""
    if shell(["git", "merge-base", "--is-ancestor", target, name], cwd=cwd)[0] == 0:
        return None, []
    if not path.exists():
        return None, [f"the plan branch does not hold the tip of {target}, and its worktree {path} is missing"]
    code, output = shell(command, cwd=path)
    if code != 0:
        return None, [f"the sync of the plan branch with {target} stopped in {path}:\n{output.strip()}"]
    return output.strip(), []


def record_merge_runs(plan, passed):
    """Records each run that passed on the merged tree at the merge commit, which holds that tree."""
    if not passed:
        return
    problems = Problems(load_plan(plan["dir"]))
    start = test.tree_state()
    for check_type, name, output in passed:
        print(test.record_run(problems, "merge", check_type, name, True, start, test.ran_names(output)))
    test.commit_records(problems, plan["id"])


def merged_tree_errors(plan):
    """The failures of the checks on the merged tree and the runs that passed on it as (type, name, output): the full
    check, then the runs of `plan_runs`. A run with a recorded pass that still holds on the merged tree does not start.
    Each check runs in a new process, so a plan that changes the tools is checked with its own tools."""
    # a feature that joined the plan after its creation leaves the tables of the milestone stale; the merge owns them
    progress.regenerate()
    shell(["git", "add", "--", "docs/milestones"])
    # the staged squash is the work of a tool, so the commit order check accepts its source files
    code, output = tool("check", env={TOOL_COMMIT: "1"})
    if code != 0:
        return [f"python -m tools.check fails:\n{output}"], []
    project = load_project()
    runs, skipped = plan_runs(plan, project)
    for line in skipped:
        print(line)
    problems = Problems(plan)
    failures = test.demand_errors([problems], [name for _, name in demand_lines(plan, project)], "python -m tools.plan_close check")
    outputs, passed = [], []
    for args in runs:
        check_type, name = ("COMMAND", args[0].split()[1]) if args else ("SUITE", "")
        if note := test.accepted_pass(problems, check_type, name):
            print(note)
            continue
        code, output = tool("test", *args)
        outputs.append(output)
        if code != 0:
            failures.append(f"{repr(args[0]) if args else 'the whole suite'} fails:\n{output}")
        else:
            passed.append((check_type, name, output))
    print(test.count_line(outputs, accepted=test.accepted_tests(problems)))
    return failures, passed


def plan_runs(plan, project):
    """The runs of the test tool for the checks of a plan: first the whole suite, then each command of the
    Verification section that is not on demand. Returns the arguments of each run and a skip line for each on-demand
    check, in the order of `demand_lines`."""
    own = test.on_demand(project)
    commands = [name for check_type, name in plan_checks(plan) if check_type == "COMMAND" and name not in own]
    skipped = [test.skip_line(check_type, name) for check_type, name in demand_lines(plan, project)]
    return [[]] + [[f"COMMAND {name} passes"] for name in dict.fromkeys(commands)], skipped


def pending_finding(value):
    return bool(re.match(r"^(?:finding )?draft-", value))


def extension_errors(plan):
    path = plan["dir"] / "extensions.md"
    errors = []
    known = [milestone["id"] for milestone in milestones()]
    for row in extension_rows(path):
        if row["Extension"].startswith("Setup:") and pending_finding(row["Detail"]):
            errors.append(f"D800: resolve {row['ID']} before close. A draft cannot close a finding.")
            continue
        if row["Decision"] in FEATURE_EXTENSIONS and row["Detail"] in known:
            continue
        if row["Decision"] == "dropped" and 1 <= words(row["Detail"]) <= RECORD_WORDS:
            continue
        errors.append(
            f"{rel(path)}: {row['ID']} needs the decision 'feature' or 'refactor' with a milestone id, or 'dropped' with a reason of max {RECORD_WORDS} words"
        )
    return errors


def gate(plan, milestone, problems):
    base = close_base(plan)
    errors = []
    if not clean_tree():
        errors.append(unclean() + "\nDiscard the changes of an interrupted close, then run again")
    changed = [name for name in git("diff", "--name-only", base, "HEAD").splitlines() if name.startswith(roots())]
    if changed:
        errors.append("a source or test file changed after the merge of the plan, revert the change: " + " ".join(changed))
    errors += [f"step {step_id} is not complete" for step_id in open_steps(plan, milestone, problems)]
    errors += plan_problem_errors(problems)
    errors += [
        f"D906: resolve {row['ID']} in the main repository. A draft cannot close a finding."
        for row in problems.rows
        if row["Severity"] == "Pre-existing" and (not row["Answer"] or pending_finding(row["Answer"]))
    ]
    errors += manual_line_errors(plan, milestone, problems)
    if not problems.last(("tuning done",)):
        errors.append("problems.md is not processed, run python -m tools.plan_close tuning")
    errors += extension_errors(plan)
    errors += close_setup_errors(base)
    errors += approval_errors(plan, problems, "close", base)
    errors += [f"memory lint: {error}" for error in memory_lint.errors(strict=True)]
    errors += progress.check_errors()
    errors += licenses.errors()
    errors += security.audit_errors(security.project_binding(), security.changed_paths(f"{base}^", base))
    errors += security_state(plan, problems, f"{base}^", base)[2]
    if errors:
        fail("plan gate:\n" + "\n".join(errors))
    # the tests of the plan passed on this tree at the merge, and no source or test file changed since
    code, output = tool("check")
    if code != 0:
        fail(f"plan gate:\npython -m tools.check fails:\n{output}")


def plan_checks(plan):
    """The checks of the Verification section of a plan as (type, name)."""
    lines = (section(plan["text"], "Verification") or "").split("\n")
    return [check for line in lines if line.startswith("- ") and (check := parse_check(line[2:]))]


def demand_lines(plan, project=None):
    project = project or load_project()
    lines = []
    for check_type, name in plan_checks(plan):
        target = test.demand_target(check_type, name, project)
        if target and (check_type, target) not in lines:
            lines.append((check_type, target))
    return lines


def fix_bug(plan, milestone, bug_id):
    plan["meta"]["done"].append(bug_id)
    save_plan(plan)
    row = progress.remove_bug(milestone, bug_id)
    progress.regenerate()
    commit(f"Bug fixed: {milestone['id']} {bug_id}\n\n{row['Bug']}")


def fix_one(bug_id):
    plan, milestone, problems = context()
    gate(plan, milestone, problems)
    record = problems.last(("bug verified", "bug verified withdrawn"), bug_id)
    row = target_row(plan, milestone, bug_id)
    if plan["field"] != "bugs" or not row or not record or record["type"] != "bug verified":
        fail(f"{bug_id} is not a verified bug of the fix plan {plan['id']}")
    if not passes(row["Acceptance"], bug_id, problems):
        fail(f"the acceptance check of {bug_id} does not pass")
    fix_bug(plan, milestone, bug_id)
    print(f"Bug fixed: {milestone['id']} {bug_id}")


def prune(folder):
    extensions = folder / "extensions.md"
    if extensions.exists() and not extension_rows(extensions):
        extensions.unlink()
    problems = folder / "problems.md"
    if problems.exists():
        loaded = Problems({"dir": folder, "archived": False})
        if not loaded.rows and not loaded.records:
            problems.unlink()
    evidence = folder / "evidence"
    if evidence.is_dir() and not any(evidence.iterdir()):
        evidence.rmdir()


def remove_worktree(plan_id):
    """Removes the worktree and the branch of a closed plan. The tag of the plan keeps its commits."""
    path = worktree_path(plan_id)
    if path.exists():
        code, output = shell(["git", "worktree", "remove", "--force", str(path)])
        if code != 0:
            print(f"the worktree {path} is in use: close the programs there, then run git worktree remove --force {path}")
            return
    shell(["git", "worktree", "prune"])
    if git_ok("rev-parse", "--verify", "--quiet", f"refs/heads/{plan_branch(plan_id)}"):
        git("branch", "-D", plan_branch(plan_id))


def finish_archive():
    pending = dirty_files()
    for plan in plans():
        if plan["archived"] and any(name.startswith(plan["rel"] + "/") for name in pending):
            progress.regenerate()
            commit(f"Plan closed: {plan['id']}")
            remove_worktree(plan["id"])
            print(f"Plan closed: {plan['id']}")
            return True
    return False


def close():
    require_main()
    if finish_archive():
        return
    plan, milestone, problems = context()
    gate(plan, milestone, problems)
    done = plan["meta"]["done"]
    stopped = stopped_ids(problems)
    for item in plan["ids"]:
        row = target_row(plan, milestone, item)
        if item in done or not row or row.get("State") == "dropped" or item in stopped:
            continue
        if plan["field"] == "bugs":
            record = problems.last(("bug verified", "bug verified withdrawn"), item)
            if record and record["type"] == "bug verified" and passes(row["Acceptance"], item, problems):
                fix_bug(plan, milestone, item)
        elif passes(row["Acceptance"], item, problems):
            done.append(item)
    save_plan(plan)
    tmp = plan["dir"] / "tmp"
    stop_package(tmp)
    shutil.rmtree(tmp, ignore_errors=True)
    if tmp.exists():
        fail(f"{rel(tmp)} is in use: close the manual check package, then run the close again")
    prune(plan["dir"])
    target = PLANS / "archive" / plan["dir"].name
    try:
        os.rename(plan["dir"], target)
    except OSError:
        shutil.copytree(plan["dir"], target)
        shutil.rmtree(plan["dir"])
    plan["dir"], plan["path"], plan["rel"] = target, target / "plan.md", rel(target)
    plan["meta"]["status"] = "closed"
    plan["meta"]["closed"] = today()
    save_plan(plan)
    progress.regenerate()
    commit(f"Plan closed: {plan['id']}")
    remove_worktree(plan["id"])
    print(f"Plan closed: {plan['id']}")


def block():
    plan, milestone, problems = worktree_context()
    ids = open_plan_important(problems)
    if not ids:
        fail("no Important problem is open")
    plan["meta"]["status"] = "blocked"
    save_plan(plan)
    problems.record("plan blocked", *ids)
    problems.save()
    commit(f"Plan blocked: {plan['id']}", [plan["dir"]], verify=False)
    print(f"plan {plan['id']} is blocked, ask the user: accept, drop or stop")


def answer_open(problems, choice, reason):
    """Writes the choice of the user into each open Important problem and returns the old answers."""
    ids = open_plan_important(problems)
    changed = []
    for row in problems.rows:
        if row["ID"] in ids:
            changed.append(f"{row['ID']}={row['Answer'] or 'open'}")
            row["Answer"] = f"user {choice} {reason}"
    return changed


def stop(answer):
    """Stops a plan on a decision of the user: it closes through the normal plan close with its complete steps. Each id
    with an open step stays open in the milestone, neither done nor dropped."""
    plan, milestone, problems = worktree_context()
    busy = [row["Step"] for row in plan["progress"] if row["State"] in ("in progress", "blocked")]
    if busy:
        fail(f"step {' '.join(busy)} is not complete: close it, or revert it with python -m tools.step_close revert <step>")
    steps = open_steps(plan, milestone, problems)
    items = sorted({step["Feature"] for step in all_steps(plan) if step["Step"] in steps})
    if not items:
        fail("no step is open, run plan-close")
    reason = user_reason(answer, f"Plan {plan['id']} stops, {' '.join(items)} stay open. Why does the user stop the plan?")
    changed = answer_open(problems, "stop", reason)
    problems.record("plan stopped", *items, "reason:", *reason.split(), *(["old:", *changed] if changed else []))
    problems.save()
    plan["meta"]["status"] = "in progress"
    save_plan(plan)
    commit(f"Plan stopped: {plan['id']}", [plan["dir"]], verify=False)
    print(f"plan {plan['id']} stopped, {' '.join(items)} stay open: run plan-close")


def unblock(args, answer):
    plan, milestone, problems = worktree_context()
    if plan["meta"]["status"] != "blocked":
        fail(f"plan {plan['id']} is not blocked")
    choice = args[0] if args else ""
    if choice == "accept" and len(args) == 1:
        item = ""
    elif choice == "drop" and len(args) == 2:
        item = args[1]
    else:
        fail('usage: python -m tools.plan_close unblock <accept | drop <id>> --answer "<reason of the user>"')
    if item and item not in plan["ids"]:
        fail(f"{item} is not an id of plan {plan['id']}")
    ids = open_plan_important(problems)
    reason = user_reason(answer, f"Open problems of plan {plan['id']}: {' '.join(ids)}. Why does the user choose {choice}?")
    if choice == "drop" and plan["field"] == "bugs":
        problems.record("bug verified withdrawn", item)
    changed = answer_open(problems, choice, reason)
    problems.record("plan unblocked", choice, *([item] if item else []), "old:", *changed, "new:", f"user {choice} {reason}")
    problems.save()
    plan["meta"]["status"] = "in progress"
    save_plan(plan)
    commit(f"Plan unblocked: {plan['id']}", [plan["dir"]], verify=False)
    print(f"plan {plan['id']} is in progress, record the review pass")


def bug_cases():
    """The verification of a bug asks for a failing run of its test or command acceptance before a passing run in the
    evidence of its fix step, read from a sample evidence file."""
    acceptance = "COMMAND lint_selftest passes"
    passing = "=== run\nname: lint_selftest\ncommand: lint\nhead: abc\nexit: 0\ndate: now\noutput:\nout\n=== end\n"
    failing = passing.replace("exit: 0", "expect: fail\nexit: 1")
    errors = []
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        plan = {"id": "M001-P002", "dir": Path(folder), "steps": [{"Step": "S01", "Feature": "B01", "Verification": acceptance}]}
        cases = [
            ("a command with a passing run only", passing, "B01", acceptance, True),
            ("a command with a failing run before a passing run", failing + passing, "B01", acceptance, False),
            ("a test with a passing run only", passing.replace("lint_selftest", "route_save"), "B01", "TEST route_save passes", True),
            ("a command that no step verifies", failing + passing, "B02", acceptance, True),
            ("a manual check", "", "B01", "MANUAL look", False),
        ]
        for title, text, bug_id, check, refused in cases:
            write(test.evidence_path(plan, "S01"), text)
            check_type, name = parse_check(check)
            found = bug_evidence_error(plan, bug_id, check_type, name, check)
            if (found is not None) != refused:
                errors.append(f"the bug verification of {title}: {found}")
    return errors, len(cases)


def input_cases():
    """A plan review start prints the tier, the commit `Plan created:`, the evidence folder and the dependency sources.
    Round 1 runs on deep and adds the security scope of that commit. A later round takes the tier of the changes since
    the last round."""
    plan = {"id": "M001-P002", "dir": PLANS / "M001-P002"}
    created, reviewed = "c" * 40, "e" * 40
    history = [("d" * 40, "Step closed: M001-P002 S01"), (created, "Plan created: M001-P002"), ("b" * 40, "Plan created: M001-P001")]
    changes = {reviewed: ["tools/sample.py"], created[:12]: ["docs/sample.md"]}
    common = ["start commit: cccccccccccc", "evidence: docs/plans/M001-P002/evidence", "dependency sources: /sources"]
    cases = [
        ("round 1", 0, history, ["tier: deep", *common, "scope of cccccccccccc"]),
        ("a later round after a change of code", 1, [(reviewed, "Plan reviewed: M001-P002"), *history], ["tier: standard", *common]),
        ("a later round after a change of documents", 1, history, ["tier: light", *common]),
    ]
    errors = []
    for title, count, commits, wanted in cases:
        base, last = review_bases(plan, commits)
        found = review_inputs(plan, count, base, last, changes.get, f"scope of {created[:12]}" if not count else None, "/sources", ["src", "tools"])
        if found != wanted:
            errors.append(f"the review inputs of {title}: {found}")
    return errors, len(cases)


def park_worktree(repository, old, new, branch, kept, base, config=()):
    """Moves a worktree to `new` and renames its branch to `kept`, then creates the branch and the worktree again at
    `base` under the first names. Returns the error of the first Git command that fails, or None."""
    steps = (
        ["worktree", "move", str(old), str(new)],
        ["branch", "-m", branch, kept],
        ["branch", branch, base],
        ["worktree", "add", "-q", str(old), branch],
    )
    for args in steps:
        code, output = shell(["git", *config, *args], cwd=repository)
        if code != 0:
            return f"git {' '.join(args)} failed:\n{output.strip()}"
    return None


def labelled_runs(text, plan_id, label):
    """The run log with the label on each line of the plan that has none yet."""
    lines = []
    for line in text.split("\n"):
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            row = None
        if isinstance(row, dict) and row.get("plan") == plan_id and not row.get("run"):
            line = json.dumps({**row, "run": label})
        lines.append(line)
    return "\n".join(lines)


def park(plan_id, label):
    """Keeps the result of a plan run under a label and gives the plan a new worktree at the commit of its first step
    start, for a second run. The parked worktree takes no part in a later plan close."""
    require_main()
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", label):
        fail("the label has lower case letters, digits and hyphens")
    old, new = worktree_path(plan_id), worktree_path(f"{plan_id}-{label}")
    name, kept = plan_branch(plan_id), f"{PARK_BRANCH}/{label}/{plan_id}"
    if not old.exists() or not git_ok("rev-parse", "--verify", "--quiet", f"refs/heads/{name}"):
        fail(f"{plan_id} has no worktree")
    if new.exists() or git_ok("rev-parse", "--verify", "--quiet", f"refs/heads/{kept}"):
        fail(f"the label {label} is in use for {plan_id}")
    if dirty_files(old):
        fail(f"the worktree {old} has uncommitted changes")
    starts = [line.split()[4] for path in (old / "docs" / "plans").glob(f"{plan_id}-*/problems.md") for line in read(path).split("\n") if line.startswith("- step started ") and len(line.split()) > 4]
    if starts:
        base = starts[0]
    else:
        folder = next((path.parent.relative_to(old).as_posix() for path in (old / "docs" / "plans").glob(f"{plan_id}-*/plan.md")), None)
        base = created_commit({"id": plan_id, "rel": folder}, subjects(name))
    error = park_worktree(main_root(), old, new, name, kept, base)
    if error:
        fail(error + "\nClose the programs in the worktree. Then finish the steps that the output names by hand")
    log = milestone_logs() / "agent-runs.jsonl"
    if log.exists():
        log.write_text(labelled_runs(read(log), plan_id, label), encoding="utf-8", newline="\n")
    print(f"parked: {new} on the branch {kept}")
    print(f"worktree: {old} on the branch {name} at {base}")


def park_cases():
    """A parked plan keeps its commits under the label, and its new worktree starts at the base without them. The run
    log lines of the plan take the label once."""
    config = ["-c", "user.name=selftest", "-c", "user.email=selftest@example.invalid", "-c", "core.hooksPath=.no-hooks", "-c", "commit.gpgsign=false"]
    errors = []
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        repository, old, new = Path(folder) / "repository", Path(folder) / "plan", Path(folder) / "plan-small"
        repository.mkdir()
        (repository / "a.txt").write_text("start\n", encoding="utf-8")
        for args in (["init", "-q", "-b", "milestone"], ["add", "."], ["commit", "-q", "-m", "start"], ["worktree", "add", "-q", "-b", "plan/P", str(old)]):
            shell(["git", *config, *args], cwd=repository)
        base = shell(["git", "rev-parse", "HEAD"], cwd=repository)[1].strip()
        (old / "a.txt").write_text("first run\n", encoding="utf-8")
        shell(["git", *config, "commit", "-q", "-am", "first run"], cwd=old)
        error = park_worktree(repository, old, new, "plan/P", "trial/small/P", base, config)
        kept = (new / "a.txt").read_text(encoding="utf-8") if (new / "a.txt").exists() else None
        fresh = (old / "a.txt").read_text(encoding="utf-8") if (old / "a.txt").exists() else None
        if error or kept != "first run\n" or fresh != "start\n":
            errors.append(f"a parked plan: {error}, parked {kept!r}, new {fresh!r}")
        names = shell(["git", "branch", "--format=%(refname:short)"], cwd=repository)[1].split()
        if sorted(names) != ["milestone", "plan/P", "trial/small/P"]:
            errors.append(f"the branches of a parked plan: {names}")
        if park_worktree(repository, old, new, "plan/P", "trial/small/P", base, config) is None:
            errors.append("a second park under the same label must fail")
        for path in (old, new):
            shell(["git", "worktree", "remove", "--force", str(path)], cwd=repository)
    text = "\n".join([json.dumps({"plan": "P", "agent": "a"}), json.dumps({"plan": "P", "agent": "a", "run": "first"}), json.dumps({"plan": "Q", "agent": "a"}), ""])
    found = [json.loads(line).get("run") for line in labelled_runs(text, "P", "small").split("\n") if line]
    if found != ["small", "first", None] or not labelled_runs(text, "P", "small").endswith("\n"):
        errors.append(f"the labels of the run log: {found}")
    return errors, 4


def run_cases():
    """A plan merge runs the whole suite first, then each command of the Verification section that is not on demand.
    An on-demand check gets a skip line."""
    text = "# P\n\n## Verification\n- TEST route_save passes\n- COMMAND lint passes\n- COMMAND slow_scene passes\n- MANUAL look\n"
    runs, skipped = plan_runs({"text": text}, {"on_demand": ["slow_scene"]})
    errors = []
    if runs != [[], ["COMMAND lint passes"]]:
        errors.append(f"the runs of a plan merge: {runs}")
    if len(skipped) != 1 or "slow_scene" not in skipped[0]:
        errors.append(f"the skip lines of a plan merge: {skipped}")
    started = []
    own = test.accepted_pass, test.execute
    test.accepted_pass = lambda problems, check_type, name="": "accepted the pass" if name == "held" else None
    test.execute = lambda check_type, name="": (started.append(name), (1, ""))[1]
    try:
        found = [run_check(None, "TEST", name) for name in ("held", "stale")]
    finally:
        test.accepted_pass, test.execute = own
    if found != [(True, "\naccepted the pass"), (False, "")] or started != ["stale"]:
        errors.append(f"a gate starts a check with an accepted pass again: {found} {started}")
    return errors, 3


def stop_cases():
    """A stopped plan has no open step: the steps of a stopped id no longer count, and the id stays open."""
    steps = [{"Step": "S01", "Feature": "F01"}, {"Step": "S02", "Feature": "F02"}]
    plan = {"field": "features", "steps": steps, "fixes": [], "progress": [{"Step": "S01", "State": "complete"}, {"Step": "S02", "State": "open"}]}
    milestone = {"features": [{"ID": "F01", "State": "in progress"}, {"ID": "F02", "State": "in progress"}]}
    stopped = SimpleNamespace(records=[{"type": "plan stopped", "ids": ["F02", "reason:", "the", "check", "cannot", "pass"]}])
    errors = []
    if open_steps(plan, milestone, SimpleNamespace(records=[])) != ["S02"]:
        errors.append("a running plan without a stop has the open step S02")
    if open_steps(plan, milestone, stopped) or stopped_ids(stopped) != {"F02"}:
        errors.append(f"a stopped plan: open steps {open_steps(plan, milestone, stopped)}, stopped ids {stopped_ids(stopped)}")
    return errors, 2


def setup_cases():
    """The plan gate after the merge refuses a changed setup path, committed or not, and passes an approval path."""
    config = ["-c", "user.name=selftest", "-c", "user.email=selftest@example.invalid", "-c", "core.hooksPath=.no-hooks", "-c", "commit.gpgsign=false"]
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        root = Path(folder)
        for name in ("tools/a.py", "docs/rulesets/PROJECT_RULES.md"):
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_text("start\n", encoding="utf-8")
        for args in (["init", "-q"], ["add", "."], ["commit", "-q", "-m", "Plan merged: M001-P001"]):
            shell(["git", *config, *args], cwd=root)
        base = shell(["git", "rev-parse", "HEAD"], cwd=root)[1].strip()
        (root / "docs" / "PROJECT_RULES.md").write_text("tuning\n", encoding="utf-8")
        passed = close_setup_errors(base, root)
        (root / "tools" / "a.py").write_text("change\n", encoding="utf-8")
        (root / "AGENTS.md").write_text("new\n", encoding="utf-8")
        refused = close_setup_errors(base, root)
    errors = [] if not passed else [f"an approval path after the merge is no setup change: {passed}"]
    if len(refused) != 1 or "tools/a.py" not in refused[0] or "AGENTS.md" not in refused[0] or "PROJECT_RULES" in refused[0]:
        errors.append(f"a setup path after the merge must refuse the plan gate: {refused}")
    return errors, 2


def security_cases():
    """The security scope of a plan review counts over each round of that review, and not over an earlier review."""
    first = {"type": "plan reviewed", "ids": ["0", "review", "security", "tier=deep"]}
    later = {"type": "plan reviewed", "ids": ["1", "review", "tier=standard"]}
    restart = {"type": "review restarted", "ids": ["plan", "2", "1", "review", "tier=standard"]}
    passed = {"type": "review passed", "ids": ["aaaaaaaaaaaa", "bbbbbbbbbbbb"]}
    fix = {"type": "fix added", "ids": ["S02-fix", "N01"]}
    tuned = {"type": "tuning done", "ids": []}
    cases = (
        ("a pass in round 1 with the security scope", [first, passed], True),
        ("a pass in round 2 after the security scope of round 1", [first, later, passed], True),
        ("a restarted round 2 after the security scope of round 1", [first, later, restart, passed, tuned], True),
        ("a review without the security scope", [later, passed], False),
        ("a new review after a fix step without the security scope", [first, passed, fix, later, passed], False),
        ("a new review after a pass with the security scope", [later, passed, first, later, passed], True),
        ("no review", [tuned], False),
    )
    errors = [f"{title}: the security verdict must count as {wanted}" for title, records, wanted in cases
              if review.security_reviewed(SimpleNamespace(records=records)) != wanted]
    return errors, len(cases)


def selftest():
    """A plan merge after a move of the milestone branch syncs the plan branch, and a sync with a conflict stops it.
    The sample repository stands in a temporary folder; a Git merge stands in for the sync of the worktree. A plan
    review start prints each input of the reviewer, and a plan merge runs the whole suite."""
    config = ["-c", "user.name=selftest", "-c", "user.email=selftest@example.invalid", "-c", "core.hooksPath=.no-hooks", "-c", "commit.gpgsign=false"]
    sync = ["git", *config, "merge", "--no-ff", "--no-edit", "milestone"]
    errors, inputs = input_cases()
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "extensions.md"
        for header, source in (("", ""), (" Source |", " agent |"), (" Source |", " user |")):
            table = f"| ID | Extension |{header} Decision | Detail |\n|---|---|{'---|' if header else ''}---|---|\n"
            text = table + f"| E01 | Show limits |{source} dropped | Deferred to IDEA007 |\n"
            write(path, text)
            prune(path.parent)
            if not path.exists() or read(path) != text:
                errors.append(f"archive lost extension with source {source}")
            write(path, table)
            prune(path.parent)
            if path.exists():
                errors.append("archive kept an empty extension table")
            inputs += 2
        for detail, blocked in (("finding draft-hooks", True), ("finding #12", False), ("project rule GPU limit", False)):
            write(path, table + f"| E01 | Setup: Check limits | user | dropped | {detail} |\n")
            if bool(extension_errors({"dir": path.parent})) != blocked:
                errors.append(f"unexpected extension decision for {detail}")
            inputs += 1
    found, runs = run_cases()
    errors += found
    inputs += runs
    found, stops = stop_cases()
    errors += found
    inputs += stops
    found, count = tuning_cases()
    errors += found
    inputs += count
    found, count = bug_cases()
    errors += found
    inputs += count
    found, count = setup_cases()
    errors += found
    inputs += count
    found, count = park_cases()
    errors += found
    inputs += count
    found, count = security_cases()
    errors += found
    inputs += count
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        repository, worktree = Path(folder) / "repository", Path(folder) / "worktree"
        repository.mkdir()
        for name in ("a.txt", "c.txt"):
            (repository / name).write_text("start\n", encoding="utf-8")
        for args in (["init", "-q", "-b", "milestone"], ["add", "."], ["commit", "-q", "-m", "start"], ["worktree", "add", "-q", "-b", "plan", str(worktree)]):
            shell(["git", *config, *args], cwd=repository)
        (worktree / "c.txt").write_text("plan\n", encoding="utf-8")
        shell(["git", *config, "commit", "-q", "-am", "plan change"], cwd=worktree)
        output, found = catch_up(worktree, "plan", "milestone", repository, ["git", "unknown-command"])
        if output is not None or found:
            errors.append(f"a plan branch that holds the tip of the milestone branch: {output} {found}")
        (repository / "a.txt").write_text("moved\n", encoding="utf-8")
        shell(["git", *config, "commit", "-q", "-am", "milestone moved"], cwd=repository)
        output, found = catch_up(worktree, "plan", "milestone", repository, sync)
        held = shell(["git", "merge-base", "--is-ancestor", "milestone", "plan"], cwd=repository)[0] == 0
        if found or output is None or not held:
            errors.append(f"a moved milestone branch without a conflict: {output} {found}")
        (repository / "c.txt").write_text("milestone\n", encoding="utf-8")
        shell(["git", *config, "commit", "-q", "-am", "milestone conflict"], cwd=repository)
        output, found = catch_up(worktree, "plan", "milestone", repository, sync)
        if output is not None or len(found) != 1 or "c.txt" not in found[0]:
            errors.append(f"a moved milestone branch with a conflict: {output} {found}")
        output, found = catch_up(Path(folder) / "missing", "plan", "milestone", repository, sync)
        if len(found) != 1 or "missing" not in found[0]:
            errors.append(f"a moved milestone branch without a worktree: {found}")
        shell(["git", "merge", "--abort"], cwd=worktree)
        shell(["git", "worktree", "remove", "--force", str(worktree)], cwd=repository)
    if errors:
        fail("plan_close selftest failed:\n" + "\n".join(errors))
    print(f"plan_close selftest passed: {4 + inputs} checks")


def run(args):
    if args == ["selftest"]:
        return selftest()
    answer = take_option(args, "--answer")
    by = take_option(args, "--by")
    command, rest = (args[0], args[1:]) if args else ("close", [])
    if command == "close" and not rest:
        return close()
    if command == "check":
        return check(rest, answer, by)
    if command == "verify-bug" and len(rest) == 1:
        return verify_bug(rest[0])
    if command == "merge" and len(rest) == 1:
        return merge(rest[0])
    if command == "park" and len(rest) == 2:
        return park(*rest)
    if command == "unblock":
        return unblock(rest, answer)
    if command == "stop" and not rest:
        return stop(answer)
    simple = {"sync": sync, "tuning": tuning, "reviewed": reviewed, "review-passed": review_passed, "block": block}
    if command in simple and not rest:
        return simple[command]()
    fail(
        "usage: python -m tools.plan_close [close | merge <plan> | park <plan> <label> | tuning"
        " | check [<id> --answer yes|no [--by agent]] | verify-bug <bug>]\n"
        "in the worktree of the plan: python -m tools.plan_close <sync | reviewed | review-passed | check [<name>] | block"
        ' | unblock <accept | drop <id>> --answer "<reason of the user>" | stop --answer "<reason of the user>">'
    )


if __name__ == "__main__":
    main(run)
