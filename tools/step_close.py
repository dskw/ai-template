import re
import tempfile
from pathlib import Path

from tools import docs_lint, progress, security, test
from tools._lib import (
    AGENT_ANSWER,
    changed_since,
    plan_changes,
    subjects,
    BUG_ID,
    CHECK_CELL,
    TOOL_ANSWERS,
    FEATURE_ID,
    FIX_HEADER,
    RESEARCH_CHECK,
    STEP_HEADER,
    ROOT,
    TEXT_LIMITS,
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
from tools.plan_create import default_tier
from tools.project import source_path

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
    step = find_step(plan, step_id)
    started = f"step {step_id} is in progress, implementor tier {step.get('Tier') or default_tier(step, milestone)}"
    if row["State"] == "in progress":
        print(started)
        return
    expected = progress.next_step(plan, milestone)
    if row["State"] != "open" or step_id != expected:
        fail(f"the next step is {expected}")
    errors = dependency_errors(step["Dependencies"], f"step {step_id}") if "Dependencies" in step else []
    if errors:
        fail("\n".join(errors))
    row["State"] = "in progress"
    save_plan(plan)
    problems.record("step started", step_id, git("rev-parse", "--short=12", "HEAD"))
    problems.save()
    commit(f"Step started: {plan['id']} {step_id}", [plan["dir"]])
    print(started)


def review(step_id):
    plan, milestone, problems, row = context(step_id)
    if row["State"] != "in progress":
        fail(f"step {step_id} has state {row['State']}")
    count = rounds(problems, step_id)
    if count >= MAX_ROUNDS:
        fail(f"the round cap is {MAX_ROUNDS}: answer the problems, then close the step, or {STEP_HINT}")
    if count and not further_round(step_rows(problems, step_id), count):
        fail(f"round {count} posted no Important problem and re-raised no problem: answer the problems, then close the step")
    base = step_base(problems, step_id)
    subject = f"Step reviewed: {plan['id']} {step_id}"
    tier = review_tier(changed_since(base if count == 0 else last_commit(subject) or base), code_folders(), count == 0)
    add_covered(plan, problems, step_id)
    problems.record("step reviewed", step_id)
    problems.save()
    commit(subject, [problems.path, plan["path"]])
    print(f"review round {count + 1} of step {step_id}")
    scope = security.scope(base) if count == 0 else None
    print("\n".join(review_lines(tier, base, rel(test.evidence_path(plan, step_id)), source_path(), scope)))


def code_folders(project=None):
    """The folders of source code and tools: `code_folders` of the bindings, else the source and test folders of each
    language and the tools folder."""
    project = load_project() if project is None else project
    if "code_folders" in project:
        return project["code_folders"]
    return [folder for entry in project.get("language", []) for folder in entry["source"] + entry["tests"]] + ["tools"]


def review_tier(names, folders, first_round):
    """The tier of a review round. A first step review runs on deep when its diff changes source code or a tool, else
    on standard. A later round and a short check run on standard after a fix of code, else on light."""
    roots = tuple(folder.rstrip("/") + "/" for folder in folders)
    code = any(name.startswith(roots) for name in names)
    if first_round:
        return "deep" if code else "standard"
    return "standard" if code else "light"


def last_commit(subject):
    return next((commit_hash for commit_hash, found in subjects() if found == subject), None)


def review_lines(tier, start_commit, evidence, sources, scope=None):
    """The inputs of the reviewer that a review start prints. Round 1 adds the security scope of the start commit."""
    lines = [f"tier: {tier}", f"start commit: {start_commit}", f"evidence: {evidence}", f"dependency sources: {sources}"]
    return lines + ([scope] if scope else [])


def short_check(subject_id):
    """Prints the tier of the short check after the last review round of a step or of the plan review."""
    plan, problems = problem_context()
    subject = f"Plan reviewed: {plan['id']}" if subject_id == "plan" else f"Step reviewed: {plan['id']} {subject_id}"
    since = last_commit(subject)
    if not since:
        fail(f"{subject_id} has no review round")
    print(f"tier: {review_tier(changed_since(since), code_folders(), False)}")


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
    low, high = TEXT_LIMITS["step"]
    if not low <= words(text) <= high or "|" in text:
        fail(f"the step text must have {low} to {high} words and no '|'")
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
    plan["steps"].insert(index, {"Step": step_id, "Feature": feature_id, "Text": text, "Verification": verification, "Dependencies": "none", "Tier": "standard"})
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
    low, high = TEXT_LIMITS["problem-cell"]
    if not low <= words(problem["Fix"]) <= high:
        fail(f"the Fix cell of {problem_id} must have {low} to {high} words")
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


def save_problems(plan, problems, problem_id, subject, extra=(), labels=None):
    """Writes the problems file and commits it with the files of `extra`. A row that fails the writing rules or the
    commit hook leaves the file as it was. `labels` names the source of a row in an error, for example its block."""
    ids = problem_id.split()
    before = read(problems.path)
    problems.save()
    numbers = {index: item for index, line in enumerate(problems.text.split("\n"), 1) for item in ids if line.startswith(f"| {item} |")}
    errors = [
        f"{(labels or {}).get(numbers[number], numbers[number])}: {error}"
        for error in docs_lint.lint([problems.rel])[0]
        if (match := re.match(r"^.+:(\d+): ", error)) and (number := int(match.group(1))) in numbers
    ]
    if errors:
        write(problems.path, before)
        fail("the writing rules of docs/DOCS_CONVENTIONS.md:\n" + "\n".join(errors))
    try:
        commit(f"{subject}: {plan['id']} {problem_id}", [problems.path, *extra])
    except Fail:
        write(problems.path, before)
        git("add", "--", problems.rel)
        raise


def line_error(value, name):
    if "|" in value or "\n" in value:
        return f"{name} must be one line without '|'"
    if not value.isascii():
        found = "".join(sorted({char for char in value if not char.isascii()}))
        return f"{name} must be ASCII: '{found}' breaks the encoding check of the problems file, write for example +- or x"
    return None


def one_line(value, name):
    error = line_error(value, name)
    if error:
        fail(error)
    return " ".join(value.split())


TEXT_CELLS = ("Topic", "Location", "Trigger", "Class", "Fix")


def problem_row_errors(plan, problems, row):
    errors = row_errors(row, problems.header)
    if row["Step"] != "plan" and row["Step"] not in [step["Step"] for step in all_steps(plan)]:
        errors.append(f"D900: {row['Step']} is no step of {plan['id']}")
    if words(row["Fix"]) > TEXT_LIMITS["problem-cell"][1]:
        errors.append(f"docs/REVIEW.md, Problem format: Fix is max {TEXT_LIMITS['problem-cell'][1]} words")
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


BLOCK_CELLS = ("Severity", "Rule", "Topic", "Location", "Trigger", "Class", "Fix")
COUNT_LINE = re.compile(r"^\d+ problems?$")
SENTENCE_WORDS = TEXT_LIMITS["sentence"][1]


def problem_blocks(text):
    """The problem blocks of a file of a reviewer as dictionaries of cells, and the errors of the lines that belong to
    no cell. A block starts with its Severity line; a count line and empty lines stay out."""
    blocks, errors = [], []
    for number, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line or COUNT_LINE.match(line):
            continue
        name, colon, value = line.partition(":")
        if name == "Severity":
            blocks.append({})
        if not colon or name not in BLOCK_CELLS + ("Evidence",) or not blocks or name in blocks[-1]:
            errors.append(f"line {number}: '{line[:40]}' is no new cell of a problem block")
            continue
        blocks[-1][name] = value.strip()
    return blocks, errors


def block_errors(plan, problems, cells, row):
    """The errors of one problem block against the limits of the problem format of docs/REVIEW.md."""
    errors = [f"the cell {name} is missing" for name in BLOCK_CELLS if name not in cells]
    errors += [error for name, value in cells.items() if (error := line_error(value, name))]
    if errors:
        return errors
    errors = problem_row_errors(plan, problems, row)
    for name in ("Trigger", "Class"):
        if any(words(sentence) > SENTENCE_WORDS for sentence in re.split(r"(?<=[.!?])\s+", row[name])):
            errors.append(f"docs/REVIEW.md, Problem format: a sentence of {name} has more than {SENTENCE_WORDS} words")
    return errors


def evidence_of(value):
    """The suffix and the bytes of the evidence of a block: a named file of the repository, or the steps of a
    reproduction with the observed result as text."""
    if len(value.split()) == 1:
        source = evidence_source(value)
        return source.suffix or ".txt", evidence_data(source)
    return ".txt", (value + "\n").encode("ascii")


def imported_rows(plan, problems, step_id, round_number, text):
    """The rows of the problem blocks of a reviewer file with their evidence, and the errors of each block."""
    blocks, errors = problem_blocks(text)
    rows, evidence, ids = [], [], [item["ID"] for item in problems.rows]
    for number, cells in enumerate(blocks, 1):
        row = {name: " ".join(cells.get(name, "").split()) for name in BLOCK_CELLS}
        row.update({"ID": next_id("N", ids), "Step": step_id, "Round": round_number, "Evidence": "", "Answer": "", "Check": ""})
        ids.append(row["ID"])
        found = block_errors(plan, problems, cells, row)
        if cells.get("Evidence") and not found:
            message = refused(evidence_of, cells["Evidence"])
            found = [f"Evidence: {message}"] if message else []
            if not message:
                evidence.append((row, *evidence_of(cells["Evidence"])))
        errors += [f"block {number}: {error}" for error in found]
        rows.append(row)
    return rows, evidence, errors


def import_problems(step_id, round_number, path):
    """Adds each problem block of a reviewer file as one row, in one commit. One broken cell refuses the whole file."""
    plan, problems = problem_context()
    source = Path(path) if Path(path).is_absolute() else ROOT / path
    if not source.is_file():
        fail(f"the problems file {path} of the reviewer is no file")
    rows, evidence, errors = imported_rows(plan, problems, step_id, round_number, read(source))
    if errors:
        fail("no problem is imported:\n" + "\n".join(errors))
    if not rows:
        print("0 problems imported")
        return
    targets = []
    for row, suffix, data in evidence:
        target = plan["dir"] / "evidence" / f"{row['ID']}{suffix}"
        if target.exists():
            fail(f"D910: {rel(target)} exists already")
        targets.append((target, data))
        row["Evidence"] = f"evidence/{target.name}"
    for target, data in targets:
        write_bytes(target, data)
    problems.rows += rows
    ids = " ".join(row["ID"] for row in rows)
    labels = {row["ID"]: f"block {number}" for number, row in enumerate(rows, 1)}
    try:
        save_problems(plan, problems, ids, "Problems added", [target for target, _ in targets], labels)
    except Fail:
        for target, _ in targets:
            target.unlink(missing_ok=True)
            git("add", "-A", "--", rel(target), check=False)
        raise
    print(f"problems {ids} added")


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


def fixed_answer(reference):
    """The answer `fixed <commit>` of a revision of this repository, for example HEAD after the commit of a fix."""
    code, output = shell(["git", "rev-parse", "--verify", "--quiet", "--short=12", reference + "^{commit}"])
    if code != 0:
        fail(f"D902: --fixed-by {reference} names no commit")
    return f"fixed {output.strip()}"


def open_rows(problems, step_id):
    """The problems of a step that wait for an answer of the implementor."""
    return [row for row in step_rows(problems, step_id) if not row["Answer"] and row["Severity"] != "Pre-existing"]


def answer_open(step_id, reference):
    """Answers each open problem of a step with the commit of `reference`, in one commit of the problems file."""
    plan, problems = problem_context()
    answer = fixed_answer(reference)
    rows = open_rows(problems, step_id)
    if not rows:
        print(f"step {step_id} has no open problem")
        return
    for row in rows:
        row["Answer"] = answer
    ids = " ".join(row["ID"] for row in rows)
    save_problems(plan, problems, ids, "Problems answered")
    print(f"problems {ids} answered: {answer}")


def answer_problem(problem_id, answer, replace=False, fixed_by=None):
    """Writes the answer of the implementor into one problem. A state tool writes each other answer. `fixed_by` names
    the revision of the fix, for example HEAD, in place of the answer."""
    plan, problems = problem_context()
    row = find_problem(problems, problem_id)
    answer = fixed_answer(fixed_by) if fixed_by else one_line(answer, "the answer")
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


SAMPLE_BLOCK = """Severity: {severity}
Rule: C002
Topic: empty input
Location: src/route/draw.py:88
Trigger: a route with zero points; draw() divides by len(points)
Class: every caller of draw() that passes user supplied points
Fix: {fix}
"""


def import_cases():
    """A reviewer file with two blocks gives two rows with the next ids; one over-long cell refuses the whole file and
    names its block and its cell."""
    plan = {"id": "P", "steps": [{"Step": "S01"}], "fixes": []}
    sample = Problems({"dir": ROOT / "sample-plan", "archived": True})
    sample.rows = [{"ID": "N01"}]
    good = "2 problems\n\n" + SAMPLE_BLOCK.format(severity="Important", fix="return early") + "\n" + SAMPLE_BLOCK.format(severity="Nit", fix="name it")
    rows, evidence, errors = imported_rows(plan, sample, "S01", "1", good)
    found = [] if not errors and [(row["ID"], row["Severity"], row["Round"]) for row in rows] == [("N02", "Important", "1"), ("N03", "Nit", "1")] else [f"a file with two blocks: {rows} {errors}"]
    long = good.replace("Fix: name it", "Fix: " + " ".join(["word"] * 21))
    rows, evidence, errors = imported_rows(plan, sample, "S01", "1", long)
    if len(errors) != 1 or not errors[0].startswith("block 2:") or "Fix" not in errors[0]:
        found.append(f"a file with one over-long cell: {errors}")
    rows, evidence, errors = imported_rows(plan, sample, "S01", "1", good.replace("Rule: C002\n", "", 1) + "Note: free text\n")
    if len(errors) != 2 or not any("Rule is missing" in error for error in errors):
        found.append(f"a file with a missing cell and a free line: {errors}")
    return found, 3


def tier_cases():
    """A first step review runs on deep after a change of code, else on standard; a later round on standard after a fix
    of code, else on light."""
    folders = ["src", "tools"]
    cases = [
        ("a first round after a code change", ["src/app/main.c", "docs/a.md"], True, "deep"),
        ("a first round after a tool change", ["tools/step_close.py"], True, "deep"),
        ("a first round after docs only", ["docs/design/a.md", "docs/plans/p/plan.md"], True, "standard"),
        ("a later round after a docs fix", ["docs/plans/p/problems.md"], False, "light"),
        ("a later round after a code fix", ["src/app/main.c"], False, "standard"),
    ]
    errors = [f"{title}: {found}, expected {wanted}" for title, names, first, wanted in cases if (found := review_tier(names, folders, first)) != wanted]
    project = {"language": [{"source": ["src"], "tests": ["tests"]}]}
    if code_folders(project) != ["src", "tests", "tools"] or code_folders({**project, "code_folders": ["app"]}) != ["app"]:
        errors.append(f"the code folders of a binding: {code_folders(project)}")
    return errors, len(cases) + 1


def input_cases():
    """A review start prints the tier, the start commit, the evidence path and the dependency sources; round 1 adds the
    security scope."""
    first = review_lines("deep", "abc123", "docs/plans/p/evidence/S01-test.txt", "none", "security review: no")
    wanted = ["tier: deep", "start commit: abc123", "evidence: docs/plans/p/evidence/S01-test.txt", "dependency sources: none", "security review: no"]
    errors = [] if first == wanted else [f"the inputs of round 1: {first}"]
    later = review_lines("light", "abc123", "docs/plans/p/evidence", "/deps")
    if later != ["tier: light", "start commit: abc123", "evidence: docs/plans/p/evidence", "dependency sources: /deps"]:
        errors.append(f"the inputs of a later round: {later}")
    return errors, 2


def fixed_cases():
    """The answer of --fixed-by names the resolved commit; an unknown revision is refused; the research finish answers
    only the open problems of its step; the usage names each answer form."""
    errors = []
    if fixed_answer("HEAD") != f"fixed {git('rev-parse', '--short=12', 'HEAD')}":
        errors.append(f"--fixed-by HEAD: {fixed_answer('HEAD')}")
    if not refused(fixed_answer, "no-such-revision"):
        errors.append("--fixed-by of an unknown revision passes")
    sample = Problems({"dir": ROOT / "sample-plan", "archived": True})
    sample.rows = [
        {"ID": "N01", "Step": "S01", "Severity": "Important", "Answer": ""},
        {"ID": "N02", "Step": "S01", "Severity": "Nit", "Answer": "fixed abc1234"},
        {"ID": "N03", "Step": "S01", "Severity": "Pre-existing", "Answer": ""},
        {"ID": "N04", "Step": "S02", "Severity": "Nit", "Answer": ""},
    ]
    if [row["ID"] for row in open_rows(sample, "S01")] != ["N01"]:
        errors.append(f"the open problems of a research step: {open_rows(sample, 'S01')}")
    forms = ("fixed <commit>", "fixed <repository>:<commit>", "closed <wrong|intentional|prevented> <reason>", "bug <id>", "--fixed-by", "import-problems", "short-check")
    errors += [f"the usage does not name {form}" for form in forms if form not in USAGE]
    return errors, 3 + len(forms)


def sync_cases():
    """The step gate counts a change of the plan before the sync and the resolution of a sync conflict. A protected file
    that a sync brought in, also one that both sides changed and git merged cleanly, counts only after a later change
    of the plan."""
    with tempfile.TemporaryDirectory() as folder:

        def run_git(*args):
            code, output = shell(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *args], cwd=folder)
            if code != 0:
                fail(f"git {' '.join(args)} failed in the sample repository:\n{output}")
            return output.strip()

        def put(name, text, message):
            path = Path(folder) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8", newline="\n")
            run_git("add", "--", name)
            run_git("commit", "-q", "-m", message)

        run_git("init", "-q", "-b", "milestone")
        put("tools/a.py", "a\n", "start")
        put("tools/b.py", "1\n2\n3\n4\n5\n", "start b")
        put("tools/c.py", "c\n", "start c")
        run_git("checkout", "-q", "-b", "plan")
        put("tools/b.py", "1 plan\n2\n3\n4\n5\n", "plan change of b in an earlier step")
        put("tools/c.py", "c plan\n", "plan change of c in an earlier step")
        base = run_git("rev-parse", "HEAD")
        put("tools/d.py", "d\n", "plan change of d before the sync")
        run_git("checkout", "-q", "milestone")
        put("tools/a.py", "a other plan\n", "other plan change of a")
        put("tools/b.py", "1\n2\n3\n4\n5 other plan\n", "other plan change of b")
        put("tools/c.py", "c other plan\n", "other plan change of c")
        run_git("checkout", "-q", "plan")
        shell(["git", "merge", "-q", "--no-ff", "--no-commit", "milestone"], cwd=folder)
        (Path(folder) / "tools" / "c.py").write_text("c plan and other plan\n", encoding="utf-8", newline="\n")
        run_git("add", "--", "tools/c.py")
        run_git("commit", "-q", "-m", "sync")
        synced = plan_changes(base, folder)
        put("tools/a.py", "a other plan and plan\n", "plan change of a")
        put("tools/b.py", "1 plan\n2\n3 plan\n4\n5 other plan\n", "plan change of b")
        later = plan_changes(base, folder)
    errors = []
    if "tools/a.py" in synced:
        errors.append(f"a protected file that the sync brought in counts: {synced}")
    if "tools/b.py" in synced:
        errors.append(f"a protected file that both sides changed and git merged cleanly counts: {synced}")
    if "tools/c.py" not in synced:
        errors.append(f"a resolved sync conflict does not count: {synced}")
    if "tools/d.py" not in synced:
        errors.append(f"a plan change before the sync does not count: {synced}")
    errors += [f"a later plan change of the synced file {name} does not count: {later}" for name in ("tools/a.py", "tools/b.py") if name not in later]
    return errors, 6


def confirmed_answer(args, answer, project=None):
    """The answer of a step close with `--confirmed`, which passes the yes of the user from the chat. No permission rule
    asks for it, so the tool takes it only with `confirm_step_close = "agent"`. Removes the flag from `args`."""
    if "--confirmed" not in args:
        return answer
    args.remove("--confirmed")
    project = load_project() if project is None else project
    if project.get("confirm_step_close", "prompt") != "agent" or answer is not None or args[:1] != ["close"]:
        fail('D2937: --confirmed passes the yes of the user from the chat to a step close, only with confirm_step_close = "agent"')
    return "yes"


def confirmed_cases():
    errors = []
    agent, prompt = {"confirm_step_close": "agent"}, {}
    cases = [
        ("a step close with agent", ["close", "S01", "--confirmed"], None, agent, "yes"),
        ("a step close with prompt", ["close", "S01", "--confirmed"], None, prompt, Fail),
        ("an approval-like command with agent", ["set-text", "S01", "x", "--confirmed"], None, agent, Fail),
        ("a flag beside --answer", ["close", "S01", "--confirmed"], "no", agent, Fail),
        ("a close without the flag", ["close", "S01"], None, prompt, None),
    ]
    for title, args, answer, project, wanted in cases:
        try:
            found = confirmed_answer(list(args), answer, project)
        except Fail:
            found = Fail
        if found != wanted:
            errors.append(f"--confirmed, {title}: {found}, expected {wanted}")
    return errors, len(cases)


def selftest():
    errors, count = [], 0
    for cases in (
        check_cases,
        answer_cases,
        round_cases,
        replace_cases,
        manual_cases,
        demand_cases,
        source_cases,
        check_many_cases,
        covered_cases,
        evidence_cases,
        import_cases,
        tier_cases,
        input_cases,
        fixed_cases,
        sync_cases,
        confirmed_cases,
    ):
        found, number = cases()
        errors += found
        count += number
    if errors:
        fail("step_close selftest failed:\n" + "\n".join(errors))
    print(f"step_close selftest passed: {count} checks")


USAGE = (
    "usage: python -m tools.step_close <start|review|revert|block> <step>"
    " | close <step> [--answer yes|no | --confirmed] [--by agent]"
    ' | unblock <step> --answer "<answer of the user>"'
    " | add-fix <problem> <step>"
    ' | set-text <step> "<text>" --answer yes|no'
    ' | set-dependencies <step> "<ids or none>" [--answer yes|no]'
    ' | insert-refactor <feature> "<text>" "<verification>" [--answer yes|no]'
    ' | add-check "<check>" ["<check>" ...] --source <report|problem|step>'
    ' | remove-check "<check>" ["<check>" ...] [--answer yes|no]'
    ' | add-problem <step|plan> <round> <severity> <rule> "<topic>" "<location>" "<trigger>" "<class>" "<fix>"'
    " | import-problems <step|plan> <round> <file>"
    ' | rewrite-problem <problem> <Topic|Location|Trigger|Class|Fix> "<text>"'
    " | add-evidence <problem> <file>"
    ' | answer-problem <problem> "<answer>" [--replace] | answer-problem <problem> --fixed-by <revision> [--replace]'
    ' | check-problem <problem> [<problem> ...] "<check>"'
    " | short-check <step|plan>"
    "\nanswers: fixed <commit> | fixed <repository>:<commit> | closed <wrong|intentional|prevented> <reason> | bug <id>"
)


def run(args):
    answer = take_option(args, "--answer")
    replace = "--replace" in args
    if replace:
        args.remove("--replace")
    source = take_option(args, "--source")
    fixed_by = take_option(args, "--fixed-by")
    by = take_option(args, "--by")
    if by not in (None, "agent"):
        fail("--by takes the value agent")
    answer = confirmed_answer(args, answer)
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
    elif command == "import-problems" and len(rest) == 3:
        import_problems(*rest)
    elif command == "answer-problem" and len(rest) == 1 and fixed_by:
        answer_problem(rest[0], None, replace, fixed_by)
    elif command == "answer-problem" and len(rest) == 2 and not fixed_by:
        answer_problem(*rest, replace)
    elif command == "check-problem" and len(rest) >= 2:
        check_problem(rest[:-1], rest[-1])
    elif command == "short-check" and len(rest) == 1:
        short_check(rest[0])
    else:
        fail(USAGE)


if __name__ == "__main__":
    main(run)
