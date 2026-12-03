import re
import tempfile
from pathlib import Path

from tools import docs_lint, progress, test
from tools._lib import (
    AGENT_ANSWER,
    BUG_ID,
    CHECK_CELL,
    TOOL_ANSWERS,
    FEATURE_ID,
    FIX_HEADER,
    RESEARCH_CHECK,
    STEP_HEADER,
    ROOT,
    Fail,
    Problems,
    active_plans,
    all_steps,
    approval_errors,
    ask,
    clean_tree,
    commit,
    fail,
    find_step,
    git,
    has_commit,
    load_project,
    main,
    manual_answer,
    next_id,
    MAX_ROUNDS,
    open_important,
    further_round,
    open_milestone,
    parse_check,
    problem_errors,
    product_files,
    progress_row,
    dependency_errors,
    dependency_rows,
    evidence_data,
    evidence_source,
    read,
    rel,
    require_branch,
    require_plan,
    require_worktree,
    row_errors,
    run as shell,
    save_plan,
    settled,
    take_option,
    today,
    tool,
    unclean,
    user_reason,
    words,
    write,
    write_bytes,
    write_table,
    OLD_PROBLEM_HEADER,
    PROBLEM_HEADER,
    TOPIC_PROBLEM_HEADER,
    read_table,
    table_lines,
)
from tools.approve import step_base

STEP_HINT = "revert the step with python -m tools.step_close revert, or block it after the second attempt"


def context(step_id=None):
    require_worktree()
    plan = require_plan()
    milestone = open_milestone()
    if not milestone or milestone["id"] != plan["meta"]["milestone"]:
        fail(f"the milestone of plan {plan['id']} is not open")
    require_branch()
    row = progress_row(plan, step_id) if step_id else None
    return plan, milestone, Problems(plan), row


def rounds(problems, step_id):
    """The review rounds of a step since its last revert. The unblock of a blocked step starts the count again;
    the acceptance of an open problem of a step in progress does not."""
    count, blocked = 0, False
    for record in problems.records:
        if record["ids"][:1] != [step_id]:
            continue
        if record["type"] == "step reverted" or (record["type"] == "step unblocked" and blocked):
            count, blocked = 0, False
        elif record["type"] == "step blocked":
            blocked = True
        elif record["type"] == "step reviewed":
            count += 1
    return count


def reverts(problems, step_id):
    return problems.count_since("step reverted", ("step unblocked",), step_id)


def start(step_id):
    plan, milestone, problems, row = context(step_id)
    if plan["meta"]["status"] != "in progress":
        fail(f"plan {plan['id']} is blocked")
    if row["State"] == "in progress":
        print(f"step {step_id} is in progress")
        return
    expected = progress.next_step(plan, milestone)
    if row["State"] != "open" or step_id != expected:
        fail(f"the next step is {expected}")
    step = find_step(plan, step_id)
    errors = dependency_errors(step["Dependencies"], f"step {step_id}") if "Dependencies" in step else []
    if errors:
        fail("\n".join(errors))
    row["State"] = "in progress"
    save_plan(plan)
    problems.record("step started", step_id, git("rev-parse", "--short=12", "HEAD"))
    problems.save()
    commit(f"Step started: {plan['id']} {step_id}", [plan["dir"]])
    print(f"step {step_id} is in progress")


def review(step_id):
    plan, milestone, problems, row = context(step_id)
    if row["State"] != "in progress":
        fail(f"step {step_id} has state {row['State']}")
    count = rounds(problems, step_id)
    if count >= MAX_ROUNDS:
        fail(f"the round cap is {MAX_ROUNDS}: answer the problems, then close the step, or {STEP_HINT}")
    if count and not further_round(step_rows(problems, step_id), count):
        fail(f"round {count} posted no Important problem and re-raised no problem: answer the problems, then close the step")
    add_covered(plan, problems, step_id)
    problems.record("step reviewed", step_id)
    problems.save()
    commit(f"Step reviewed: {plan['id']} {step_id}", [problems.path, plan["path"]])
    print(f"review round {count + 1} of step {step_id}")


def outside_step(path, plan_rel):
    """Whether a path lies outside the step: the memory, the setup findings, the milestones and the other plans."""
    if path.startswith("docs/memories/") or path in ("docs/MEMORY.md", "docs/ai-setup-adjustments.md"):
        return True
    if path.startswith("docs/milestones/"):
        return True
    plan_rel = plan_rel.replace("\\", "/").rstrip("/") + "/"
    return path.startswith("docs/plans/") and not path.startswith(plan_rel)


def revert(step_id):
    plan, milestone, problems, row = context(step_id)
    if row["State"] != "in progress":
        fail(f"step {step_id} has state {row['State']}")
    if reverts(problems, step_id) >= 1:
        fail(f"a step has one new attempt: run python -m tools.step_close block {step_id}")
    if not clean_tree():
        fail(unclean())
    base = step_base(problems, step_id)
    # the own commits of the plan branch only: a merge of the milestone branch brings the work of other plans
    lines = git("log", "--first-parent", "--no-merges", "--format=%H%x09%s", f"{base}..HEAD").splitlines()
    commits = [line.split("\t")[0] for line in lines]
    # a commit of memories, setup findings, milestones or other plans stays, also inside a mixed commit
    kept, mixed = [], []
    for commit_hash in commits:
        files = git("show", "--name-only", "--format=", commit_hash).splitlines()
        outside = [path for path in files if outside_step(path, plan["rel"])]
        if files and len(outside) == len(files):
            kept.append(commit_hash)
        elif outside:
            mixed.append((commit_hash, outside))
    commits = [commit_hash for commit_hash in commits if commit_hash not in kept]
    if commits:
        code, output = shell(["git", "revert", "--no-commit", *commits])
        if code != 0:
            shell(["git", "revert", "--abort"])
            fail(f"git revert failed, revert the commits of the step by hand:\n{output}")
        for commit_hash, outside in reversed(mixed):
            git("checkout", commit_hash, "--", *outside)
        git("checkout", "HEAD", "--", plan["rel"])
    for commit_hash in kept:
        print(f"kept {git('log', '--format=%h %s', '-1', commit_hash)}")
    for item in problems.rows:
        if item["Step"] == step_id and not settled(item):
            item["Answer"] = "reverted"
    problems.record("step reverted", step_id)
    problems.save()
    commit(f"Revert step {plan['id']} {step_id}")
    shell(["git", "revert", "--quit"])
    print(f"step {step_id} is reverted, the new attempt starts at round 1")


def step_rows(problems, step_id):
    return [row for row in problems.rows if row["Step"] == step_id]


def research_errors(step_id, base):
    """The errors of a research step: it adds one or more research files and changes no source or test file."""
    changed = git("diff", "--name-only", base).splitlines()
    roots = [root.rstrip("/") + "/" for entry in load_project().get("language", []) for root in entry["source"] + entry["tests"]]
    code = [name for name in changed if name.startswith(tuple(roots))]
    errors = []
    if code:
        errors.append(f"the research step {step_id} changed source or test files: {' '.join(code)}")
    if not git("diff", "--name-only", "--diff-filter=A", base, "--", "docs/research").splitlines():
        errors.append(f"the research step {step_id} added no research file, run research-run")
    return errors


def last_record(problems, step_id):
    found = [record["type"] for record in problems.records if record["ids"][:1] == [step_id]]
    return found[-1] if found else None


def step_text(text):
    text = " ".join(text.split())
    if not 1 <= words(text) <= 20 or "|" in text:
        fail("the step text must have 1 to 20 words and no '|'")
    return text


def set_text(step_id, text, answer):
    """Writes the new text of a step that is not complete, after the user approved the change. The record keeps the
    old and the new text."""
    plan, milestone, problems, row = context(step_id)
    if row["State"] == "complete":
        fail(f"step {step_id} is complete, a complete step takes no new text")
    text = step_text(text)
    step = find_step(plan, step_id)
    old = step["Text"]
    if not ask(f"Change the text of {step_id} from '{old}' to '{text}': did the user approve it?", answer):
        fail("the user did not approve the new text")
    step["Text"] = text
    heading, header, rows = ("Fix steps", FIX_HEADER, plan["fixes"]) if step in plan["fixes"] else ("Steps", STEP_HEADER, plan["steps"])
    plan["text"] = write_table(plan["text"], heading, header, rows, plan["rel"])
    save_plan(plan)
    problems.record("text changed", step_id, "old:", old, "new:", text)
    problems.save()
    commit(f"Step changed: {plan['id']} {step_id}", [plan["dir"]])
    print(f"step {step_id} has the new text")


def insert_refactor(feature_id, text, verification, answer):
    """Inserts a refactor step before the open steps of the running plan, after the approval of the user. The
    feature is a refactor feature of the milestone; the plan takes it into its features."""
    plan, milestone, problems, _ = context()
    if plan["field"] != "features":
        fail("a fix plan takes no refactor step")
    rows = [row for row in milestone["features"] if row["ID"] == feature_id]
    if not rows or rows[0]["Type"] != "refactor" or rows[0]["State"] not in ("open", "in progress"):
        fail(f"{feature_id} is not an open or in progress feature of the type refactor of {milestone['id']}")
    for other in active_plans():
        if other["id"] != plan["id"] and other["field"] == "features" and feature_id in other["ids"]:
            fail(f"the active plan {other['id']} holds {feature_id}")
    text = step_text(text)
    if not parse_check(verification):
        fail(f"the verification must be {CHECK_FORM}")
    if not ask(f"Insert the refactor step '{text}' for {feature_id} before the open steps: did the user approve it?", answer):
        fail("the user did not approve the refactor step")
    # a reverted step waits for its new attempt: it goes back to open, so the refactor step runs first
    for row in plan["progress"]:
        if row["State"] == "in progress" and last_record(problems, row["Step"]) == "step reverted":
            row["State"] = "open"
    position = next((index for index, row in enumerate(plan["progress"]) if row["State"] == "open"), None)
    if position is None:
        fail("the plan has no open step")
    step_id = next_id("S", [step["Step"] for step in all_steps(plan)])
    before = plan["progress"][position]["Step"]
    index = next(index for index, step in enumerate(plan["steps"]) if step["Step"] == before)
    plan["steps"].insert(index, {"Step": step_id, "Feature": feature_id, "Text": text, "Verification": verification, "Dependencies": "none"})
    plan["progress"].insert(position, {"Step": step_id, "Feature": feature_id, "State": "open", "Evidence": "", "Round": ""})
    if feature_id not in plan["ids"]:
        plan["ids"].append(feature_id)
    plan["text"] = write_table(plan["text"], "Steps", STEP_HEADER, plan["steps"], plan["rel"])
    plan["text"] = add_verification(plan["text"], verification)
    errors = refactor_order_errors(plan, milestone)
    if errors:
        fail("\n".join(errors))
    save_plan(plan)
    problems.record("refactor added", step_id, feature_id)
    problems.save()
    commit(f"Refactor step added: {plan['id']} {step_id}", [plan["dir"]])
    print(f"refactor step {step_id} stands before {before}")


def refactor_order_errors(plan, milestone):
    """Each open refactor step stands before each open step of a feature that is no refactor."""
    refactors = {row["ID"] for row in milestone["features"] if row["Type"] == "refactor"}
    errors, other = [], None
    for row in plan["progress"]:
        if row["State"] != "open":
            continue
        if row["Feature"] not in refactors:
            other = other or row["Step"]
        elif other:
            errors.append(f"{row['Step']}: the refactor step stands after the open step {other} of a feature that is no refactor")
    return errors


def add_verification(text, check):
    """The plan text with one more line in its verification section. A line that the section holds stays once."""
    lines = text.split("\n")
    start = lines.index("## Verification")
    end = start + 1
    while end < len(lines) and not lines[end].startswith("## "):
        end += 1
    held = [line[2:] for line in lines[start + 1 : end] if line.startswith("- ")]
    if check in held:
        return text
    last = max((index for index in range(start + 1, end) if lines[index].startswith("- ")), default=start)
    lines.insert(last + 1, f"- {check}")
    return "\n".join(lines)


CHECK_FORM = "'TEST <name> passes', 'COMMAND <name> passes' or 'MANUAL <name>'"


def check_lines(checks):
    """The check lines of one call, each once. A line that breaks the form of a check line fails the whole call."""
    checks = list(dict.fromkeys(" ".join(check.split()) for check in checks))
    bad = [check for check in checks if not parse_check(check)]
    if bad:
        fail(f"no check line is changed, each line must be {CHECK_FORM}:\n" + "\n".join(bad))
    return checks


def add_checks(text, checks):
    """The plan text with each check line in its verification section."""
    for check in checks:
        text = add_verification(text, check)
    return text


def removal_errors(plan, checks):
    """The errors of a removal of check lines: a line that the verification does not hold, or that a step or a named
    dependency row needs."""
    lines = plan["text"].split("\n")
    start = lines.index("## Verification")
    end = next((index for index in range(start + 1, len(lines)) if lines[index].startswith("## ")), len(lines))
    held = lines[start + 1 : end]
    validations = {item["ID"]: item["Validation"] for item in dependency_rows()}
    named = sorted({item for step in plan["steps"] for item in step.get("Dependencies", "").split() if item in validations})
    errors = []
    for check in checks:
        if f"- {check}" not in held:
            errors.append(f"the verification of {plan['id']} does not hold '{check}'")
        errors += [f"step {step['Step']} names '{check}' as its verification" for step in all_steps(plan) if step["Verification"] == check]
        errors += [f"the dependency {item} that a step names adds '{check}'" for item in named if validations[item] == check]
    return errors


def remove_checks(text, checks):
    """The plan text without the check lines in its verification section."""
    lines = text.split("\n")
    start = lines.index("## Verification")
    end = next((index for index in range(start + 1, len(lines)) if lines[index].startswith("## ")), len(lines))
    gone = {f"- {check}" for check in checks}
    return "\n".join(lines[: start + 1] + [line for line in lines[start + 1 : end] if line not in gone] + lines[end:])


CHECK_SOURCE = re.compile(r"^(report|N\d{2,3}|S\d{2}(-fix)?)$")


def source_error(source, plan):
    if not source or not CHECK_SOURCE.match(source):
        return "--source must be report, a problem id or a step id"
    if source.startswith("S") and source not in [step["Step"] for step in all_steps(plan)]:
        return f"--source {source} is no step of {plan['id']}"
    return None


def record_checks(plan, problems, checks, source):
    added = [check for check in checks if add_verification(plan["text"], check) != plan["text"]]
    plan["text"] = add_checks(plan["text"], added)
    for check in added:
        problems.record("check added", source, *check.split())
    return added


SHARED_STEMS = ("mod", "common", "lib", "main", "__init__")
SHARED_LIMIT = 10


def test_name(path, project):
    parts = path.split("/")
    stem, dot, extension = parts[-1].rpartition(".")
    support = str(project.get("test_support", "")).strip("/")
    if "tests" not in parts[:-1] or not dot or stem in SHARED_STEMS or (support and path.startswith(support + "/")):
        return None
    for language in project.get("language", []):
        if f".{extension}" in language.get("extensions", []) and any(path.startswith(folder.rstrip("/") + "/") for folder in language.get("tests", [])):
            return stem
    return None


def module_names(path, project):
    parts = path.split("/")
    stem, dot, extension = parts[-1].rpartition(".")
    language = next((item for item in project.get("language", []) if f".{extension}" in item.get("extensions", [])), None)
    folders = language.get("source", []) + language.get("tests", []) if language and dot else []
    if not any(path.startswith(folder.rstrip("/") + "/") for folder in folders):
        return set()
    name = parts[-2] if stem in SHARED_STEMS and len(parts) > 1 else stem
    return set() if stem in SHARED_STEMS and name in ("src", "tests") else {name.replace("-", "_")}


def names_module(text, names):
    pattern = "|".join(re.escape(name) for name in sorted(names))
    qualified = re.compile(rf"(^|[^\w])({pattern})::|::({pattern})\b")
    imported = re.compile(rf"^\s*(pub\s+)?(use|mod|import|from)\s.*\b({pattern})\b")
    return any(qualified.search(line) or imported.match(line) for line in text.split("\n"))


def covered_tests(changed, files, project, read_file):
    tests = {name: path for path in files if (name := test_name(path, project)) and path not in changed}
    texts = {}
    found, shared = set(), []
    for path in sorted(changed):
        names = module_names(path, project) if not test_name(path, project) else set()
        if not names:
            continue
        own = {name for name, test_path in tests.items() if names_module(texts.setdefault(test_path, read_file(test_path)), names)}
        if len(own) > SHARED_LIMIT:
            shared.append(path)
        else:
            found |= own
    return sorted(found), shared


def add_covered(plan, problems, step_id):
    project = load_project()
    base = step_base(problems, step_id)
    changed = set(git("diff", "--name-only", "--diff-filter=d", base).splitlines())
    changed |= set(git("ls-files", "--others", "--exclude-standard").splitlines())
    files = [path for path in sorted(set(git("ls-files").splitlines()) | changed) if (ROOT / path).is_file()]
    found, shared = covered_tests(changed, files, project, lambda path: read(ROOT / path))
    if shared:
        print(f"more than {SHARED_LIMIT} tests run through each of these shared files, run the full suite as D1017 names it: {' '.join(shared)}")
    names = [name for name in found if not test.is_on_demand("TEST", name, project)]
    added = record_checks(plan, problems, [f"TEST {name} passes" for name in names], step_id)
    if added:
        save_plan(plan)
        print("check lines of the tests that run through the changed files:\n" + "\n".join(f"- {check}" for check in added))
    return added


def add_check(checks, source):
    plan, milestone, problems, _ = context()
    checks = check_lines(checks)
    error = source_error(source, plan)
    if error:
        fail(error)
    added = record_checks(plan, problems, checks, source)
    if added:
        save_plan(plan)
        problems.save()
        commit(f"Checks added: {plan['id']} {len(added)} lines", [plan["dir"]])
    print("the verification holds:\n" + "\n".join(f"- {check}" for check in checks))


def remove_check(checks, answer):
    """Removes check lines from the verification of the running plan, for tests that a step deleted on a decision of
    the user, after one approval for the whole list. When one line must stay, no line is removed."""
    plan, milestone, problems, _ = context()
    checks = check_lines(checks)
    errors = removal_errors(plan, checks)
    if errors:
        fail("no check is removed:\n" + "\n".join(errors))
    listed = "\n".join(f"- {check}" for check in checks)
    if not ask(f"Remove these checks from the verification of {plan['id']}:\n{listed}\nDid the user approve it?", answer):
        fail("the user did not approve the removal")
    plan["text"] = remove_checks(plan["text"], checks)
    save_plan(plan)
    commit(f"Checks removed: {plan['id']} {len(checks)} lines", [plan["dir"]])
    print("the verification does not hold:\n" + listed)


def set_dependencies(step_id, cell, answer=None):
    """Writes the Dependencies cell of a step of the running plan, for a row that a review found, and adds the
    validation of each named row that is a check to the verification of the plan. A cell that drops a named row loosens
    the plan, so it needs the approval of the user."""
    plan, milestone, problems, row = context(step_id)
    step = find_step(plan, step_id)
    if step in plan["fixes"]:
        fail(f"{step_id} is a fix step, it has no Dependencies cell")
    cell = " ".join(cell.split())
    errors = dependency_errors(cell, step_id)
    if errors:
        fail("\n".join(errors))
    old = step["Dependencies"]
    removed = [item for item in old.split() if item != "none" and item not in cell.split()]
    if removed:
        if not ask(f"Remove {' '.join(removed)} from the dependencies of {step_id}: did the user approve it?", answer):
            fail("the user did not approve the removal")
        problems.record("dependencies removed", step_id, "old:", old, "new:", cell)
        problems.save()
    step["Dependencies"] = cell
    plan["text"] = write_table(plan["text"], "Steps", STEP_HEADER, plan["steps"], plan["rel"])
    validations = {item["ID"]: item["Validation"] for item in dependency_rows()}
    for item in cell.split() if cell != "none" else []:
        if parse_check(validations[item]):
            plan["text"] = add_verification(plan["text"], validations[item])
    save_plan(plan)
    commit(f"Dependencies changed: {plan['id']} {step_id}", [plan["dir"]])
    print(f"step {step_id} names the dependencies {cell}")


def close(step_id, answer, by=None):
    plan, milestone, problems, row = context(step_id)
    subject = f"Step closed: {plan['id']} {step_id}"
    if row["State"] == "complete":
        if not has_commit(subject):
            commit(subject)
        print(subject)
        return
    if row["State"] != "in progress":
        fail(f"step {step_id} has state {row['State']}")
    step = find_step(plan, step_id)
    if plan["field"] == "features":
        pattern, known = FEATURE_ID, {item["ID"] for item in milestone["features"]}
    else:
        pattern, known = BUG_ID, {item["ID"] for item in milestone["bugs"]}
    added = add_covered(plan, problems, step_id)
    if added:
        problems.save()
        commit(f"Checks added: {plan['id']} {len(added)} lines", [problems.path, plan["path"]])
    errors = []
    if not pattern.match(step["Feature"]) or step["Feature"] not in known:
        errors.append(f"the id {step['Feature']} of the step is not in the tables of {milestone['id']}")
    count = rounds(problems, step_id)
    if count == 0:
        errors.append("the step has no review, run review-step")
    errors += problem_errors(step_rows(problems, step_id), STEP_HINT, count)
    errors += approval_errors(plan, problems, step_id, step_base(problems, step_id))
    if step["Verification"] == RESEARCH_CHECK:
        errors += research_errors(step_id, step_base(problems, step_id))
    if errors:
        fail("step gate:\n" + "\n".join(errors))
    kind, name = parse_check(step["Verification"])
    if kind == "MANUAL":
        passed, source = manual_answer([problems], name, f"Manual check {name} of step {step_id}: did it pass?", answer)
        problems.record("manual passed" if passed else "manual failed", step_id, name, git("rev-parse", "--short=12", "HEAD"))
        problems.save()
        text = manual_source(by, passed) if source == "answer" else f"{source} holds, no product file changed since"
        test.append_evidence(plan, step_id, name, "MANUAL", 0 if passed else 1, text)
        if not passed:
            commit(f"Manual check recorded: {plan['id']} {step_id}", [problems.path])
            errors.append(f"the manual check {name} failed")
    elif test.is_on_demand(kind, name):
        error = demand_error(problems, step_id, kind, name)
        if error:
            errors.append(error)
    elif kind == "COMMAND":
        code, output = test.execute(kind, name, plan, step_id)
        if code != 0:
            errors.append(f"the verification '{step['Verification']}' fails:\n{output}")
    # one call of the runner: the verification and each test file that the step changed or added
    names = [name] if kind == "TEST" and not test.is_on_demand(kind, name) else []
    names += [item for item in test.changed_tests(step_base(problems, step_id)) if item not in names]
    if names:
        code, output = test.execute("TEST", names, plan, step_id)
        if code != 0:
            errors.append(f"the tests {' '.join(names)} fail:\n{output}")
    if not test.evidence_path(plan, step_id).is_file():
        errors.append("the evidence file is missing")
    # the step of a bug shows that its test caught the bug: a failing run before a passing run
    if plan["field"] == "bugs" and step in plan["steps"] and kind == "TEST" and not test.failed_before_passed(plan, step_id, name):
        errors.append(
            f"the evidence of {step_id} must show a failing run of {name} before a passing run:"
            f" run python -m tools.test {name} --step {step_id} on the code before the fix"
        )
    code, output = tool("check")
    if code != 0:
        errors.append(f"python -m tools.check fails:\n{output}")
    if errors:
        fail("step gate:\n" + "\n".join(errors))
    row["State"], row["Evidence"], row["Round"] = "complete", f"evidence/{step_id}-test.txt", str(count)
    save_plan(plan)
    progress.regenerate()
    commit(subject)
    print(subject)


def demand_error(problems, step_id, kind, name, project=None):
    if not test.is_on_demand(kind, name, project):
        return None
    passed, note = test.recorded_pass([problems], name)
    return None if passed else f'{note}: run python -m tools.test "{kind} {name} passes" --step {step_id} alone'


def block(step_id):
    plan, milestone, problems, row = context(step_id)
    if row["State"] != "in progress":
        fail(f"step {step_id} has state {row['State']}")
    if reverts(problems, step_id) == 0:
        fail(f"a block needs a failed second attempt: {STEP_HINT}")
    row["State"], row["Round"] = "blocked", str(rounds(problems, step_id))
    plan["meta"]["status"] = "blocked"
    save_plan(plan)
    problems.record("step blocked", step_id, *open_important(step_rows(problems, step_id), rounds(problems, step_id)))
    problems.save()
    commit(f"Step blocked: {plan['id']} {step_id}", [plan["dir"]])
    print(f"step {step_id} is blocked, ask the user")


def unblock(step_id, answer):
    """Takes the decision of the user on the open Important problems of a blocked step, or of a step in progress
    after its last review round, so the step goes on without a revert."""
    plan, milestone, problems, row = context(step_id)
    held = open_important(step_rows(problems, step_id), rounds(problems, step_id))
    if row["State"] != "blocked" and not (row["State"] == "in progress" and held):
        fail(f"step {step_id} has state {row['State']} and no open Important problem")
    reason = user_reason(answer, f"Open problems of step {step_id}: {' '.join(held) or 'see the step blocked record'}. What does the user decide?")
    changed = []
    for item in step_rows(problems, step_id):
        if not settled(item):
            changed.append(f"{item['ID']}={item['Answer'] or 'open'}")
            item["Answer"] = f"user {reason}"
    problems.record("step unblocked", step_id, "old:", *changed, "new:", f"user {reason}")
    problems.save()
    row["State"] = "in progress"
    plan["meta"]["status"] = "in progress"
    save_plan(plan)
    commit(f"Step unblocked: {plan['id']} {step_id}", [plan["dir"]])
    print(f"step {step_id} is in progress")


def add_fix(problem_id, step_id):
    plan, milestone, problems, _ = context()
    origin = find_step(plan, step_id)
    rows = [row for row in problems.rows if row["ID"] == problem_id]
    if not rows or rows[0]["Step"] != "plan" or rows[0]["Severity"] != "Important" or settled(rows[0]):
        fail(f"{problem_id} must be an open Important problem of the plan review")
    problem = rows[0]
    if any(row["Rule"] == problem["Rule"] and row["Answer"].startswith("fix ") for row in problems.rows):
        fail(f"the rule {problem['Rule']} has a fix step in this plan close: run python -m tools.plan_close block")
    if not 1 <= words(problem["Fix"]) <= 20:
        fail(f"the Fix cell of {problem_id} must have 1 to 20 words")
    fix_id = next_id("S", [step["Step"] for step in all_steps(plan)]) + "-fix"
    plan["fixes"].append(
        {"Step": fix_id, "Feature": origin["Feature"], "Problem": problem_id, "Text": problem["Fix"], "Verification": origin["Verification"]}
    )
    plan["progress"].append({"Step": fix_id, "Feature": origin["Feature"], "State": "open", "Evidence": "", "Round": ""})
    plan["meta"]["status"] = "in progress"
    save_plan(plan)
    problem["Answer"] = f"fix {fix_id}"
    problems.record("fix added", fix_id, problem_id)
    problems.save()
    commit(f"Fix step added: {plan['id']} {fix_id}", [plan["dir"]])
    print(f"fix step {fix_id} added, run step-run")


def problem_context():
    """The plan of the problem commands: the plan of this worktree, or the plan in close in the main repository."""
    plan = require_plan()
    require_branch()
    return plan, Problems(plan)


def find_problem(problems, problem_id):
    rows = [row for row in problems.rows if row["ID"] == problem_id]
    if not rows:
        fail(f"{problems.rel}: the problem {problem_id} does not exist")
    return rows[0]


def save_problems(plan, problems, problem_id, subject, extra=()):
    """Writes the problems file and commits it with the files of `extra`. A row that fails the writing rules or the
    commit hook leaves the file as it was."""
    ids = problem_id.split()
    before = read(problems.path)
    problems.save()
    numbers = {index for index, line in enumerate(problems.text.split("\n"), 1) if line.startswith(tuple(f"| {item} |" for item in ids))}
    errors = [error for error in docs_lint.lint([problems.rel])[0] if (match := re.match(r"^.+:(\d+): ", error)) and int(match.group(1)) in numbers]
    if errors:
        write(problems.path, before)
        fail("the writing rules of docs/DOCS_CONVENTIONS.md:\n" + "\n".join(errors))
    try:
        commit(f"{subject}: {plan['id']} {problem_id}", [problems.path, *extra])
    except Fail:
        write(problems.path, before)
        git("add", "--", problems.rel)
        raise


def one_line(value, name):
    if "|" in value or "\n" in value:
        fail(f"{name} must be one line without '|'")
    if not value.isascii():
        found = "".join(sorted({char for char in value if not char.isascii()}))
        fail(f"{name} must be ASCII: '{found}' breaks the encoding check of the problems file, write for example +- or x")
    return " ".join(value.split())


TEXT_CELLS = ("Topic", "Location", "Trigger", "Class", "Fix")


def problem_row_errors(plan, problems, row):
    errors = row_errors(row, problems.header)
    if row["Step"] != "plan" and row["Step"] not in [step["Step"] for step in all_steps(plan)]:
        errors.append(f"D900: {row['Step']} is no step of {plan['id']}")
    if words(row["Fix"]) > 20:
        errors.append("docs/REVIEW.md, Problem format: Fix is max 20 words")
    return errors


def add_problem(cells):
    """Appends one problem row that a review posted. The tool gives it the next id."""
    plan, problems = problem_context()
    names = ["Step", "Round", "Severity", "Rule", "Topic", "Location", "Trigger", "Class", "Fix"]
    row = {name: one_line(value, name) for name, value in zip(names, cells)}
    row.update({"ID": next_id("N", [item["ID"] for item in problems.rows]), "Evidence": "", "Answer": "", "Check": ""})
    errors = problem_row_errors(plan, problems, row)
    if errors:
        fail("the problem is not added:\n" + "\n".join(errors))
    problems.rows.append(row)
    save_problems(plan, problems, row["ID"], "Problem added")
    print(f"problem {row['ID']} added")


def rewrite_problem(problem_id, cell, text):
    """Rewrites one text cell of a posted problem, for example a character that the encoding check refuses."""
    plan, problems = problem_context()
    row = find_problem(problems, problem_id)
    if cell not in TEXT_CELLS:
        fail(f"D901: the rewrite command changes only the cells {', '.join(TEXT_CELLS)}")
    row[cell] = one_line(text, cell)
    errors = problem_row_errors(plan, problems, row)
    if errors:
        fail("the problem is not rewritten:\n" + "\n".join(errors))
    save_problems(plan, problems, problem_id, "Problem rewritten")
    print(f"problem {problem_id} rewritten")


def add_evidence(problem_id, path):
    """Copies the log of a failing run, or the steps of a reproduction with the observed result, into the evidence
    folder of the plan and links it in the Evidence cell of the problem."""
    plan, problems = problem_context()
    row = find_problem(problems, problem_id)
    if "Evidence" not in problems.header:
        fail(f"D910: {problems.rel} has a table without the column Topic, it takes no evidence")
    if row["Evidence"]:
        fail(f"D910: {problem_id} links the evidence {row['Evidence']} already")
    source = evidence_source(path)
    target = plan["dir"] / "evidence" / f"{problem_id}{source.suffix or '.txt'}"
    if target.exists():
        fail(f"D910: {rel(target)} exists already")
    write_bytes(target, evidence_data(source))
    row["Evidence"] = f"evidence/{target.name}"
    try:
        save_problems(plan, problems, problem_id, "Evidence", [target])
    except Fail:
        target.unlink(missing_ok=True)
        git("add", "-A", "--", rel(target), check=False)
        raise
    print(f"evidence of {problem_id}: {rel(target)}")


def commit_error(reference, repositories):
    """The error of the commit of a fixed answer: a commit of this repository, or `<name>:<commit>` of a repository
    that the binding names."""
    name, _, commit_hash = reference.rpartition(":")
    folder = None
    if name:
        if name not in repositories:
            return f"D902: {name} is no repository of [repositories] in tools/project.toml"
        folder = repositories[name]
        if not Path(folder).is_dir():
            return f"D902: the repository {name} does not exist at {folder}"
    if shell(["git", "cat-file", "-e", commit_hash + "^{commit}"], cwd=folder)[0] != 0:
        return f"D902: {commit_hash} is no commit" + (f" of the repository {name}" if name else "")
    return None


def replace_error(row, replace):
    """The refusal of an answer to a problem that has an answer, unless the caller replaces it on purpose."""
    if row["Answer"].startswith(TOOL_ANSWERS):
        return f"D909: the answer '{row['Answer']}' of {row['ID']} comes from a tool and stays. A fix step answers its own problems"
    if row["Answer"] and not replace:
        return f"D902: {row['ID']} has the answer '{row['Answer']}'. Check the problem id, or pass --replace to replace that answer"
    return None


def answer_problem(problem_id, answer, replace=False):
    """Writes the answer of the implementor into one problem. A state tool writes each other answer."""
    plan, problems = problem_context()
    row = find_problem(problems, problem_id)
    answer = one_line(answer, "the answer")
    error = replace_error(row, replace)
    if error:
        fail(error)
    if answer.startswith(TOOL_ANSWERS):
        fail("D909: a tool writes the answers reverted, user and fix. A user answer needs the user key: run the unblock command")
    if not AGENT_ANSWER.match(answer):
        fail("D902: the answer must be 'fixed <commit>', 'fixed <repository>:<commit>', 'closed <wrong|intentional|prevented> <reason>' or 'bug <id>'")
    if (row["Severity"] == "Pre-existing") != answer.startswith("bug "):
        fail("D906: a Pre-existing problem takes the answer 'bug <id>', and only such a problem takes it")
    error = commit_error(answer.split()[1], load_project().get("repositories", {})) if answer.startswith("fixed ") else None
    if error:
        fail(error)
    row["Answer"] = answer
    save_problems(plan, problems, problem_id, "Problem answered")
    print(f"problem {problem_id} answered")


def checked_rows(problems, problem_ids, value):
    value = one_line(value, "the check")
    if not CHECK_CELL.match(value):
        fail("D904: the check must be 'confirmed', 're-raised <trigger>' or 'carried <id>'")
    if len(set(problem_ids)) != len(problem_ids):
        fail("D904: each problem id stands once")
    rows = [find_problem(problems, problem_id) for problem_id in problem_ids]
    if value.startswith("carried "):
        carrier = find_problem(problems, value.split()[1])
        for row in rows:
            if carrier["ID"] <= row["ID"] or carrier["Step"] != row["Step"]:
                fail(f"D904: the carrier {carrier['ID']} must be a later row of the step of {row['ID']}")
    return rows, value


def check_problem(problem_ids, value):
    plan, problems = problem_context()
    rows, value = checked_rows(problems, problem_ids, value)
    for row in rows:
        row["Check"] = value
    save_problems(plan, problems, " ".join(problem_ids), "Problem checked")
    print(f"problems {' '.join(problem_ids)} checked" if len(rows) > 1 else f"problem {problem_ids[0]} checked")


def manual_source(by, passed):
    if by == "agent":
        return f"checked by the agent on request of the user: {'passed' if passed else 'failed'}"
    return f"answer of the user: {'yes' if passed else 'no'}"


SAMPLE_PLAN = "# P\n\n## Steps\n\n## Verification\n- TEST route_save passes\n\n## Notes\n"


def refused(function, *args):
    """The message of a refusal of the call, or None when the call passes."""
    try:
        function(*args)
    except Fail as error:
        return str(error)
    return None


def check_cases():
    errors = []
    three = ["TEST alpha passes", "COMMAND beta passes", "MANUAL gamma"]
    text = add_checks(SAMPLE_PLAN, check_lines(three))
    if [line for line in text.split("\n") if line.startswith("- ")] != ["- TEST route_save passes"] + [f"- {check}" for check in three]:
        errors.append(f"add-check with three lines: the verification is\n{text}")
    message = refused(check_lines, ["TEST alpha passes", "TEST beta", "MANUAL gamma"])
    if not message or "TEST beta" not in message:
        errors.append(f"add-check with one bad line: {message}")
    plan = {"id": "P", "text": text, "steps": [{"Step": "S01", "Verification": "TEST route_save passes", "Dependencies": "none"}], "fixes": []}
    if removal_errors(plan, three) or remove_checks(text, three) != SAMPLE_PLAN:
        errors.append(f"remove-check with three lines: {removal_errors(plan, three)}")
    found = removal_errors(plan, ["TEST alpha passes", "TEST route_save passes", "TEST delta passes"])
    if len(found) != 2 or "S01" not in found[0] or "delta" not in found[1]:
        errors.append(f"remove-check with a needed and a missing line: {found}")
    return errors, 4


def answer_cases():
    """A fixed answer names a commit of this repository or of each repository of the binding."""
    repositories = {"own": str(ROOT), **load_project().get("repositories", {})}
    errors, count = [], 0
    for name, folder in repositories.items():
        code, output = shell(["git", "rev-parse", "HEAD"], cwd=folder) if Path(folder).is_dir() else (1, "")
        cases = [(f"{name}:{output.strip()}", code == 0), (f"{name}:{'0' * 40}", False)]
        for reference, wanted in cases:
            error = commit_error(reference, repositories)
            if (error is None) != wanted:
                errors.append(f"the answer fixed {reference}: {error or 'passes'}, expected {'a pass' if wanted else 'a refusal'}")
        count += len(cases)
    cases = [(git("rev-parse", "--short", "HEAD"), True), ("unknown:" + git("rev-parse", "HEAD"), False)]
    for reference, wanted in cases:
        error = commit_error(reference, repositories)
        if (error is None) != wanted:
            errors.append(f"the answer fixed {reference}: {error or 'passes'}, expected {'a pass' if wanted else 'a refusal'}")
    return errors, count + len(cases)


def round_cases():
    """A further review round starts after an Important problem of the last round or after a re-raised problem."""
    base = {"Step": "S01", "Rule": "C001", "Topic": "t", "Location": "l", "Trigger": "t", "Class": "c", "Fix": "f"}
    important = {**base, "ID": "N01", "Round": "1", "Severity": "Important", "Answer": "fixed abc1234", "Check": ""}
    nit = {**base, "ID": "N02", "Round": "2", "Severity": "Nit", "Answer": "fixed abc1234", "Check": ""}
    cases = [
        ("an Important problem of round 1", [important], 1, True),
        ("a confirmed Important problem and a Nit of round 2", [{**important, "Check": "confirmed"}, nit], 2, False),
        ("a re-raised problem and no new Important problem", [{**important, "Check": "re-raised the trigger stays"}, nit], 2, True),
        ("a re-raised problem that a later row carries", [{**important, "Check": "carried N02"}, nit], 2, False),
        ("a re-raised problem that the user accepted", [{**important, "Answer": "user accepted", "Check": "re-raised x"}], 2, False),
    ]
    errors = [f"{title}: a further round {'is refused' if wanted else 'starts'}" for title, rows, held, wanted in cases if further_round(rows, held) != wanted]
    return errors, len(cases)


def replace_cases():
    """An answered problem takes a new answer only with --replace, and the refusal names the old answer."""
    cases = [
        ("an open problem", {"ID": "N01", "Answer": ""}, False, None),
        ("an answered problem", {"ID": "N01", "Answer": "fixed abc1234"}, False, "fixed abc1234"),
        ("an answered problem with --replace", {"ID": "N01", "Answer": "fixed abc1234"}, True, None),
        ("a tool answer with --replace", {"ID": "N01", "Answer": "fix S04-fix"}, True, "fix S04-fix"),
    ]
    errors = []
    for title, row, replace, wanted in cases:
        error = replace_error(row, replace)
        if (error is None) != (wanted is None) or (wanted and wanted not in error):
            errors.append(f"{title}: {error or 'passes'}, expected {wanted or 'a pass'}")
    return errors, len(cases)


def manual_cases():
    """A file in a folder of a manual check counts as a product file, also under the documents folder, so a gate asks
    again after a change of such a file."""
    folders = ["docs/design/assets_source"]
    cases = [
        ("an asset source of a manual check", "docs/design/assets_source/trooper/walk.png", folders, True),
        ("a Markdown file of a manual check folder", "docs/design/assets_source/trooper/notes.md", folders, True),
        ("an asset source without the binding", "docs/design/assets_source/trooper/walk.png", [], False),
        ("a design document", "docs/design/GAME_CONCEPT.md", folders, False),
        ("a file beside the folder", "docs/design/assets_source_old/walk.png", folders, False),
        ("a source file", "crates/game/src/main.rs", folders, True),
        ("a tool file", "tools/step_close.py", folders, False),
    ]
    errors = [
        f"{title}: {'no product file' if wanted else 'a product file'}, expected the reverse"
        for title, name, held, wanted in cases
        if (product_files([name], held) == [name]) != wanted
    ]
    return errors, len(cases)


def demand_cases():
    """The step gate asks a recorded pass of an on-demand verification of either kind and runs no other check for it."""
    project = {"on_demand": ["perf_scene"]}
    sample = Problems({"dir": ROOT / "sample-plan", "archived": True})
    cases = [
        ("an on-demand TEST line without a pass", "TEST", "perf_scene", '"TEST perf_scene passes" --step S02'),
        ("an on-demand COMMAND line without a pass", "COMMAND", "perf_scene", '"COMMAND perf_scene passes" --step S02'),
        ("a TEST line that is not on demand", "TEST", "route_save", None),
        ("a MANUAL line of the same name", "MANUAL", "perf_scene", None),
    ]
    errors = []
    for title, kind, name, wanted in cases:
        error = demand_error(sample, "S02", kind, name, project)
        if (error is None) != (wanted is None) or (wanted and wanted not in error):
            errors.append(f"{title}: {error or 'passes'}, expected {wanted or 'no on-demand gate'}")
    return errors, len(cases)


def source_cases():
    plan = {"id": "P", "text": SAMPLE_PLAN, "steps": [{"Step": "S01", "Verification": "TEST route_save passes"}], "fixes": []}
    sample = Problems({"dir": ROOT / "sample-plan", "archived": True})
    added = record_checks(plan, sample, ["TEST route_save passes", "TEST alpha passes", "TEST beta passes"], "N03")
    records = [line for line in sample.text.split("\n") if line.startswith("- check added")]
    wanted = [f"- check added N03 TEST {name} passes {today()}" for name in ("alpha", "beta")]
    errors = [] if added == ["TEST alpha passes", "TEST beta passes"] and records == wanted else [f"add-check of two new lines and a held line: {records}"]
    parsed = [refused(sample.parse, line, 1) or sample.parse(line, 1)["type"] for line in records]
    if parsed != ["check added"] * len(records):
        errors.append(f"a check added record does not parse: {parsed}")
    for source, wanted_error in (("report", None), ("N03", None), ("S01", None), ("S02", "no step"), ("yes", "--source"), (None, "--source")):
        error = source_error(source, plan)
        if (error is None) != (wanted_error is None) or (wanted_error and wanted_error not in error):
            errors.append(f"add-check with the source {source}: {error or 'passes'}")
    return errors, 8


def covered_cases():
    project = {
        "test_support": "crates/game/tests/support",
        "language": [
            {"extensions": [".rs"], "source": ["crates"], "tests": ["crates"]},
            {"extensions": [".py"], "source": ["app"], "tests": ["tests"]},
        ],
    }
    texts = {
        "crates/game/tests/rifle_fire.rs": "use game::weapons::Rifle;\n",
        "crates/game/tests/menu_open.rs": "fn main() { let count = self.weapons; }\n",
        "crates/game/tests/wave_spawn.rs": "mod support;\nuse support::harness::start;\n",
        "crates/game/tests/support/harness.rs": "pub fn start() {}\n",
        "tests/route_save.py": "from app import storage\n",
        "tests/route_draw.py": "import app.canvas\n",
    }
    texts.update({f"tests/menu_{number}.py": "from app import theme\n" for number in range(SHARED_LIMIT + 1)})
    cases = [
        ("a changed source module", ["crates/game/src/weapons.rs"], ["rifle_fire"], []),
        ("a changed folder module", ["crates/game/src/weapons/mod.rs"], ["rifle_fire"], []),
        ("a changed crate root", ["crates/game/src/lib.rs"], [], []),
        ("a changed test support module", ["crates/game/tests/support/harness.rs"], ["wave_spawn"], []),
        ("a changed Python module", ["app/storage.py"], ["route_save"], []),
        ("a changed test file only", ["crates/game/tests/rifle_fire.rs"], [], []),
        ("a shared module and a module", ["app/theme.py", "app/storage.py"], ["route_save"], ["app/theme.py"]),
    ]
    errors = []
    for title, changed, wanted, shared in cases:
        found = covered_tests(set(changed), sorted(texts), project, texts.get)
        if found != (wanted, shared):
            errors.append(f"covered tests of {title}: {found}, expected {(wanted, shared)}")
    return errors, len(cases)


def check_many_cases():
    sample = Problems({"dir": ROOT / "sample-plan", "archived": True})
    sample.rows = [{"ID": f"N0{number}", "Step": "S01", "Check": ""} for number in range(1, 6)]
    rows, value = checked_rows(sample, ["N01", "N02", "N03", "N04"], "confirmed")
    errors = [] if [row["ID"] for row in rows] == ["N01", "N02", "N03", "N04"] and value == "confirmed" else [f"check-problem of four ids: {rows}"]
    for title, ids, check, wanted in (
        ("an id that does not exist", ["N01", "N09"], "confirmed", "N09"),
        ("an id twice", ["N01", "N01"], "confirmed", "once"),
        ("a carrier before a checked row", ["N01", "N05"], "carried N04", "N04"),
    ):
        message = refused(checked_rows, sample, ids, check)
        if not message or wanted not in message:
            errors.append(f"check-problem with {title}: {message}")
    if any(row["Check"] for row in sample.rows):
        errors.append("check-problem wrote a cell before the validation of each id")
    return errors, 5


def evidence_cases():
    """A problems file from before the Evidence column reads with an empty cell and writes the new header; the cell
    takes only a file of the evidence folder; a copied text file gets LF line endings."""
    cells = ("N01", "S01", "1", "Nit", "C002", "zoom", "a.py:1", "t", "c", "f", "", "")
    row = dict(zip(TOPIC_PROBLEM_HEADER, cells))
    text = "\n".join(["## Problems", *table_lines(TOPIC_PROBLEM_HEADER, [row]), "", "## Records", ""])
    rows = read_table(text, "Problems", PROBLEM_HEADER, "sample", [OLD_PROBLEM_HEADER, TOPIC_PROBLEM_HEADER])
    errors = [] if rows[0]["Evidence"] == "" and rows[0]["Fix"] == "f" else [f"a problems file without the Evidence column: {rows}"]
    written = write_table(text, "Problems", PROBLEM_HEADER, rows, "sample").split("\n")
    if written[1] != table_lines(PROBLEM_HEADER, [])[0] or len(written[3].split(" |")) != len(PROBLEM_HEADER) + 1:
        errors.append(f"the next write of a problems file without the Evidence column: {written[1:4]}")
    for value, wanted in (("evidence/N01.txt", None), ("evidence/N01.png", None), ("tmp/logs/run.txt", "D910"), ("evidence/S01-test.txt", "D910")):
        found = row_errors({**rows[0], "Evidence": value})
        if (wanted is None and found) or (wanted and not any(wanted in error for error in found)):
            errors.append(f"the Evidence cell {value}: {found}")
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder) / "run.txt"
        source.write_bytes(b"line one\r\nline two\r\n")
        if evidence_data(source) != b"line one\nline two\n":
            errors.append(f"a copied log with CRLF: {evidence_data(source)!r}")
    return errors, 7


def selftest():
    errors, count = [], 0
    for cases in (check_cases, answer_cases, round_cases, replace_cases, manual_cases, demand_cases, source_cases, check_many_cases, covered_cases, evidence_cases):
        found, number = cases()
        errors += found
        count += number
    if errors:
        fail("step_close selftest failed:\n" + "\n".join(errors))
    print(f"step_close selftest passed: {count} checks")


def run(args):
    answer = take_option(args, "--answer")
    replace = "--replace" in args
    if replace:
        args.remove("--replace")
    source = take_option(args, "--source")
    by = take_option(args, "--by")
    if by not in (None, "agent"):
        fail("--by takes the value agent")
    command, rest = (args[0], args[1:]) if args else ("", [])
    if args == ["selftest"]:
        return selftest()
    if command in ("start", "review", "revert", "block") and len(rest) == 1:
        {"start": start, "review": review, "revert": revert, "block": block}[command](rest[0])
    elif command == "close" and len(rest) == 1:
        close(rest[0], answer, by)
    elif command == "unblock" and len(rest) == 1:
        unblock(rest[0], answer)
    elif command == "add-fix" and len(rest) == 2:
        add_fix(*rest)
    elif command == "set-text" and len(rest) == 2:
        set_text(*rest, answer)
    elif command == "insert-refactor" and len(rest) == 3:
        insert_refactor(*rest, answer)
    elif command == "set-dependencies" and len(rest) == 2:
        set_dependencies(*rest, answer)
    elif command == "add-check" and rest:
        add_check(rest, source)
    elif command == "remove-check" and rest:
        remove_check(rest, answer)
    elif command == "add-problem" and len(rest) == 9:
        add_problem(rest)
    elif command == "rewrite-problem" and len(rest) == 3:
        rewrite_problem(*rest)
    elif command == "add-evidence" and len(rest) == 2:
        add_evidence(*rest)
    elif command == "answer-problem" and len(rest) == 2:
        answer_problem(*rest, replace)
    elif command == "check-problem" and len(rest) >= 2:
        check_problem(rest[:-1], rest[-1])
    else:
        fail(
            "usage: python -m tools.step_close <start|review|revert|block> <step>"
            " | close <step> [--answer yes|no] [--by agent]"
            ' | unblock <step> --answer "<answer of the user>"'
            " | add-fix <problem> <step>"
            ' | set-text <step> "<text>" --answer yes|no'
            ' | set-dependencies <step> "<ids or none>" [--answer yes|no]'
            ' | insert-refactor <feature> "<text>" "<verification>" [--answer yes|no]'
            ' | add-check "<check>" ["<check>" ...] --source <report|problem|step>'
            ' | remove-check "<check>" ["<check>" ...] [--answer yes|no]'
            ' | add-problem <step|plan> <round> <severity> <rule> "<topic>" "<location>" "<trigger>" "<class>" "<fix>"'
            ' | rewrite-problem <problem> <Topic|Location|Trigger|Class|Fix> "<text>"'
            " | add-evidence <problem> <file>"
            ' | answer-problem <problem> "<answer>" [--replace] | check-problem <problem> [<problem> ...] "<check>"'
        )


if __name__ == "__main__":
    main(run)
