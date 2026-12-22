import copy
import re
import tempfile
from pathlib import Path

from tools import check_package, project, test, wiki_write
from tools._lib import (
    ROOT,
    BUG_HEADER,
    BUG_ID,
    OLD_BUG_HEADERS,
    FEATURE_ID,
    FIX_HEADER,
    MILESTONE_HEADER,
    MILESTONES,
    OLD_STEP_HEADER,
    PROGRESS_HEADER,
    RESEARCH_ID,
    STEP_HEADER,
    RECORD_WORDS,
    TEXT_LIMITS,
    Fail,
    FEATURE_TYPES,
    MILESTONE_RECORD_TYPES,
    Problems,
    active_plan,
    active_plans,
    add_milestone_record,
    all_steps,
    ask,
    branch,
    commit,
    dirty_files,
    document_title,
    milestone_title,
    evidence_data,
    evidence_source,
    extension_rows,
    in_worktree,
    load_project,
    merged,
    require_main,
    worktree_path,
    expected_branch,
    fail,
    find_milestone,
    git,
    git_dir,
    merging,
    main,
    main_root,
    milestones,
    next_id,
    open_milestone,
    parse_check,
    plan_branch,
    plans,
    read,
    read_meta,
    read_table,
    record_lines,
    rel,
    require_branch,
    required_steps,
    run as shell,
    save_milestone,
    plain_state,
    split_row,
    stopped_ids,
    table_lines,
    take_option,
    today,
    user_reason,
    words,
    write,
    write_bytes,
)

PROGRESS = MILESTONES / "PROGRESS.md"


def derive(milestone, all_plans):
    own = [
        plan
        for plan in all_plans
        if plan["meta"]["milestone"] == milestone["id"] and plan["meta"]["status"] != "draft" and plan["field"] == "features"
    ]
    for row in milestone["features"]:
        if row["State"] in ("dropped", "migrated"):
            continue
        references = [plan for plan in own if row["ID"] in plan["ids"]]
        row["Plans"] = " ".join(plan["id"] for plan in references)
        done = any(plan["archived"] and row["ID"] in plan["meta"]["done"] for plan in references)
        if done and all(plan["archived"] for plan in references):
            row["State"] = "done"
        else:
            row["State"] = "in progress" if references else "open"


def stored_order():
    """The ids of the draft rows of PROGRESS.md, in row order. This is the order in which the drafts open."""
    if not PROGRESS.exists():
        return []
    found = []
    for line in read(PROGRESS).splitlines():
        cells = split_row(line) if line.startswith("|") else []
        if len(cells) == len(MILESTONE_HEADER) and plain_state(cells[-1]) == "draft":
            found.append(cells[0].split(" ")[0])
    return found


def draft_order(all_milestones, order=None):
    """The drafts in opening order: the given or stored order first, a draft without a row after them by id."""
    stored = stored_order() if order is None else order
    found = [m for m in all_milestones if m["meta"]["status"] == "draft" and not m["archived"]]
    return sorted(found, key=lambda m: (stored.index(m["id"]) if m["id"] in stored else len(stored), m["id"]))


def progress_text(all_milestones, order=None):
    # a draft counts from its first commit on, so the table never names a file that the repository does not hold
    tracked = set(git("ls-files", "--", rel(MILESTONES)).splitlines())
    rows = []
    # the drafts fill the places of the drafts in id order, so the table of a project without an order does not change
    queue = iter(draft_order(all_milestones, order))
    all_milestones = [next(queue) if m["meta"]["status"] == "draft" and not m["archived"] else m for m in all_milestones]
    for milestone in all_milestones:
        if milestone["meta"]["status"] == "draft" and milestone["rel"] not in tracked:
            continue
        rows.append(
            {
                "Milestone": f"{milestone['id']} {milestone['name']}",
                "Features": str(len(milestone["features"])),
                "Done": str(sum(row["State"] == "done" for row in milestone["features"])),
                "Bugs": str(len(milestone["bugs"])),
                "Status": milestone["meta"]["status"],
            }
        )
    return "\n".join(table_lines(MILESTONE_HEADER, rows)) + "\n"


def regenerate(order=None):
    # the tables of the milestone belong to the main repository; a worktree of a plan never writes them
    if in_worktree():
        return
    all_milestones = milestones()
    all_plans = plans()
    for milestone in all_milestones:
        if milestone["meta"]["status"] == "draft":
            continue
        before = copy.deepcopy(milestone["features"])
        derive(milestone, all_plans)
        if before != milestone["features"]:
            save_milestone(milestone)
    text = progress_text(all_milestones, order)
    if not PROGRESS.exists() or read(PROGRESS) != text:
        write(PROGRESS, text)


def withdrawn(plan):
    problems = Problems(plan)
    result = set()
    for record in problems.records:
        if record["type"] == "bug verified withdrawn":
            result.add(record["ids"][0])
    return result


def check_errors():
    try:
        all_milestones = milestones()
        all_plans = plans()
    except Fail as error:
        return [str(error)]
    errors = []
    tracked = set(git("ls-files").splitlines())
    by_id = {milestone["id"]: milestone for milestone in all_milestones}
    opened = [m["id"] for m in all_milestones if m["meta"]["status"] == "open"]
    if len(opened) > 1:
        errors.append("two milestone files have status open: " + " ".join(opened))
    for milestone in all_milestones:
        name, status = milestone["rel"], milestone["meta"]["status"]
        if milestone["archived"] and status != "closed":
            errors.append(f"{name}: an archived milestone has status {status}")
        if not milestone["archived"] and status == "closed":
            errors.append(f"{name}: a closed milestone is not in archive/")
        if status == "closed" and milestone["bugs"]:
            errors.append(f"{name}: a closed milestone has a Bugs table with rows")
        for row in milestone["features"]:
            if row["State"] == "migrated":
                match = re.fullmatch(r"(M\d{3})-(F\d{2})", row["Plans"])
                target = by_id.get(match.group(1)) if match else None
                if not target or match.group(2) not in [item["ID"] for item in target["features"]]:
                    errors.append(f"{name}: {row['ID']} is migrated to an unknown feature '{row['Plans']}'")
    for plan in all_plans:
        name, status = f"{plan['rel']}/plan.md", plan["meta"]["status"]
        if status == "draft":
            if name in tracked:
                errors.append(f"{name}: a committed plan file has status draft")
            continue
        if plan["archived"] and status != "closed":
            errors.append(f"{name}: an archived plan has status {status}")
        if not plan["archived"] and status == "closed":
            errors.append(f"{name}: a closed plan is not in archive/")
        milestone = by_id.get(plan["meta"]["milestone"])
        if not milestone:
            errors.append(f"{name}: milestone {plan['meta']['milestone']} does not exist")
            continue
        if milestone["meta"]["status"] == "draft":
            errors.append(f"{name}: the milestone {milestone['id']} is a draft, only the open milestone has plans")
        pattern = FEATURE_ID if plan["field"] == "features" else BUG_ID
        for item in plan["ids"]:
            if not pattern.match(item):
                errors.append(f"{name}: a {plan['meta']['type']} plan references the id {item}")
        if plan["field"] == "features":
            known = {row["ID"] for row in milestone["features"]}
        elif plan["archived"]:
            known = set(plan["ids"])
        else:
            known = {row["ID"] for row in milestone["bugs"]} | set(plan["meta"]["done"]) | withdrawn(plan)
        for item in plan["ids"]:
            if item not in known:
                errors.append(f"{name}: the id {item} is not in the tables of {milestone['id']}")
        for row in plan["progress"]:
            if row["State"] == "complete" and not (row["Evidence"] and (plan["dir"] / row["Evidence"]).is_file()):
                errors.append(f"{plan['rel']}/progress.md: the complete step {row['Step']} has no evidence file")
    if errors:
        return errors
    # the tables of the milestone belong to the main repository; a worktree of a plan can not rewrite a stale one
    if in_worktree():
        return errors
    for milestone in all_milestones:
        if milestone["meta"]["status"] == "draft":
            continue
        before = copy.deepcopy(milestone["features"])
        derive(milestone, all_plans)
        if before != milestone["features"]:
            errors.append(f"{milestone['rel']}: the feature table is stale, run python -m tools.progress")
    if not PROGRESS.exists() or read(PROGRESS) != progress_text(all_milestones):
        errors.append("docs/milestones/PROGRESS.md is stale, run python -m tools.progress")
    return errors


def undecided(plan):
    path = plan["dir"] / "extensions.md"
    return [row["ID"] for row in extension_rows(path) if not row["Decision"]]


def next_step(plan, milestone):
    required = [step["Step"] for step in required_steps(plan, milestone)]
    rows = [row for row in plan["progress"] if row["Step"] in required]
    for state in ("in progress", "open"):
        for row in rows:
            if row["State"] == state:
                return row["Step"]
    return None


def status():
    if project.errors():
        print("not initialized, run project-init")
        return
    if merging():
        print("resume: inspect the unfinished merge or rebase with git status before continuing")
        return
    if branch() != expected_branch():
        print(f"wrong branch {branch() or 'detached HEAD'}, check out {expected_branch()}")
        return
    milestone = open_milestone()
    window = wiki_write.status_line()
    if window:
        print(window)
    if not in_worktree():
        return main_status(milestone)
    plan = active_plan()
    if not plan and ROOT.name.startswith("team-"):
        name = ROOT.name.removeprefix("team-")
        print(f"team work {name}: no plan binds it. Close it in the main repository with python -m tools.team close {name}")
        return
    if not plan:
        print(f"the branch {branch()} has no active plan, work in the main repository")
        return
    from tools import recovery

    print(f"plan {plan['id']}: {plan['meta']['status']}")
    dirty = dirty_files()
    problems = Problems(plan)
    blocked = [row["Step"] for row in plan["progress"] if row["State"] == "blocked"]
    for step_id in blocked:
        record = problems.last(("step blocked",), step_id)
        print(f"blocked step {step_id}: open problems {' '.join(record['ids'][1:]) if record else ''}")
    if plan["meta"]["status"] == "blocked" and not blocked:
        record = problems.last(("plan blocked",))
        print(f"blocked plan: open problems {' '.join(record['ids']) if record else ''}")
    step_id = blocked[0] if blocked else None
    progress = f"{plan['rel']}/progress.md"
    if progress in dirty:
        previous = branch_text(plan, "progress.md")
        rows = read_table(previous, None, PROGRESS_HEADER, progress) if previous else []
        for row in plan["progress"]:
            if row not in rows:
                print(f"uncommitted step {row['Step']}: {row['State']}")
        print("resume: inspect the uncommitted step transition in progress.md before continuing")
        return
    if plan["meta"]["status"] == "in progress":
        # a stopped plan goes to its close with its complete steps
        step_id = None if stopped_ids(problems) else next_step(plan, milestone)
        if step_id:
            step = next(step for step in all_steps(plan) if step["Step"] == step_id)
            print(f"next step {step_id} {step['Feature']}: {step['Text']}")
        else:
            print("no open step, run plan-close")
    print(f"undecided extensions: {len(undecided(plan))}")
    recovery.report(plan, problems, step_id, dirty)


def main_status(milestone):
    """The status of the main repository: each active plan with its worktree, and the features and bugs that no
    active plan holds."""
    if (git_dir() / "PLAN_MERGE").exists():
        print("resume: inspect the interrupted plan merge and preserve local changes before continuing plan-close")
        return
    dirty = dirty_files()
    if any(name.startswith("docs/plans/archive/") for name in dirty):
        print("resume: inspect the uncommitted plan archive before continuing plan-close")
        return
    found = active_plans()
    if found and dirty:
        print("resume: inspect uncommitted changes in the main repository with git status and git diff --cached before continuing")
    for plan in found:
        if merged(plan["id"]):
            print(f"plan {plan['id']}: in close, run plan-close")
        else:
            print(f"plan {plan['id']}: {plan['meta']['status']} in the worktree {worktree_path(plan['id'])}")
    if not found:
        print("no active plan")
    from tools import team

    for name, path, _ in team.opened(main_root()):
        print(f"team work {name}: no plan binds it, in the worktree {path}")
    if len(found) > 1:
        print("each agent starts in the worktree of its plan: change the directory right before each agent start")
    bindings = load_project()
    if bindings.get("graphics_tests"):
        holders = test.slot_holders(bindings)
        print(f"graphics test slots: {len(holders)} of {test.graphics_slots(bindings)} held, a further run waits for a free slot")
        for line in holders:
            print(f"  {line}")
    open_status(milestone, found)
    for draft in draft_order(milestones()):
        print(f"draft milestone {draft['id']} {draft['name']}")


def open_status(milestone, found):
    if not milestone:
        print("no open milestone")
        return
    held = {item for plan in found for item in plan["ids"]}
    features = [row["ID"] for row in milestone["features"] if row["State"] in ("open", "in progress") and row["ID"] not in held]
    bugs = [row["ID"] for row in milestone["bugs"] if row["ID"] not in held]
    if features:
        print(f"milestone {milestone['id']}: open features {' '.join(features)}")
        if bugs:
            print(f"milestone {milestone['id']}: open bugs {' '.join(bugs)}")
    elif bugs and not any(row["State"] in ("open", "in progress") for row in milestone["features"]):
        print(f"bugfix phase: {' '.join(bugs)}")
    elif bugs:
        print(f"milestone {milestone['id']}: open bugs {' '.join(bugs)}")
    elif not found:
        print(f"milestone {milestone['id']}: no open feature and no bug, run milestone-close")


FILLED, EMPTY = "\u25b0", "\u25b1"
PLAN_MARKS = {"feature": "(F)", "fix": "(B)"}
FEATURE_MARKS = {"done": "\u25fc", "in progress": "\u25e9", "open": "\u25a2", "dropped": "\u2612", "migrated": "\u2317"}


def feature_lines(features):
    marks = "".join(FEATURE_MARKS[row["State"]] for row in sorted(features, key=lambda row: row["ID"]))
    legend = " ".join(f"{mark} {state}" for state, mark in FEATURE_MARKS.items())
    plans_legend = " ".join(f"{mark} {plan_type}" for plan_type, mark in PLAN_MARKS.items())
    return ["Features:", marks, f"{legend}  {plans_legend}"]


def branch_text(plan, name):
    code, output = shell(["git", "show", f"refs/heads/{plan_branch(plan['id'])}:{plan['rel']}/{name}"])
    return output if code == 0 else None


def branch_state(plan):
    """The status, the steps and their states as the branch of an active plan holds them: its worktree writes them there."""
    if plan["archived"]:
        return plan
    text, progress = branch_text(plan, "plan.md"), branch_text(plan, "progress.md")
    if text is None or progress is None:
        return plan
    name = f"{plan_branch(plan['id'])}:{plan['rel']}"
    return {
        **plan,
        "meta": {**plan["meta"], "status": read_meta(text, f"{name}/plan.md")["status"]},
        "steps": read_table(text, "Steps", STEP_HEADER, f"{name}/plan.md", OLD_STEP_HEADER),
        "fixes": read_table(text, "Fix steps", FIX_HEADER, f"{name}/plan.md"),
        "progress": read_table(progress, None, PROGRESS_HEADER, f"{name}/progress.md"),
    }


def plan_steps(plan, milestone):
    """The count of finished steps and of all steps: a complete step and a step of a dropped item count as finished."""
    plan = branch_state(plan)
    steps = [step["Step"] for step in all_steps(plan)]
    required = {step["Step"] for step in required_steps(plan, milestone)}
    complete = {row["Step"] for row in plan["progress"] if row["State"] == "complete"}
    finished = [step for step in steps if step not in required or step in complete]
    return len(finished), len(steps)


def plan_line(name, plan_type, finished, total, closed):
    """One plan line: the percentage of finished steps, padded to the width of 100%, one bar cell per step and the closed mark."""
    percent = 100 * finished // total if total else 0
    mark = " (closed)" if closed else ""
    display_type = "feature" if plan_type == "refactor" else plan_type
    return f"{name} {PLAN_MARKS[display_type]}: {percent:>3}% {FILLED * finished}{EMPTY * (total - finished)}{mark}"


def milestone_line(milestone):
    return f"Current Milestone: {milestone['id']} {milestone_title(milestone)}"


def milestone_lines(current, drafts, found):
    lines = []
    for milestone in ([current] if current else []) + drafts:
        lines.append(f"{milestone['id']} ({milestone['meta']['status']}) {milestone_title(milestone)}")
        for plan in found:
            state = plan["meta"]["status"]
            if plan["meta"]["milestone"] == milestone["id"] and state != "closed" and not plan.get("archived"):
                number = plan["id"].split("-")[1]
                lines.append(f"- {number} ({'open' if state == 'in progress' else state}) {document_title(plan)}".rstrip())
    return lines or ["No open or draft milestones."]


def overview_lines():
    milestone = open_milestone()
    if not milestone:
        return ["no open milestone"]
    lines = [milestone_line(milestone), *feature_lines(milestone["features"])]
    for plan in plans():
        if plan["meta"]["milestone"] != milestone["id"] or plan["meta"]["status"] == "draft":
            continue
        finished, total = plan_steps(plan, milestone)
        lines.append(plan_line(plan["id"].split("-")[1], plan["meta"]["type"], finished, total, plan["meta"]["status"] == "closed"))
    return lines


def check_text(text, limit, name):
    if not 1 <= words(text) <= limit:
        fail(f"{name} must have 1 to {limit} words")
    if "|" in text or "\n" in text:
        fail(f"{name} must be one line without '|'")
    error = ascii_error(text, name)
    if error:
        fail(error)


def ascii_error(text, name):
    found = "".join(sorted({char for char in text if not char.isascii()}))
    if found:
        return f"{name} must be ASCII: '{found}' breaks the encoding check of the milestone file, write for example +- or x"
    return None


def bug_cell_errors(row):
    """The errors of the cells of a new bug row: a '|' or a non-ASCII character."""
    if any("|" in value for value in row.values()):
        return ["a cell must not hold '|'"]
    return [error for key, value in row.items() if (error := ascii_error(value, f"the cell {key}"))]


def commit_milestone(milestone, message):
    """Saves the milestone file and commits it through the commit hook. A refused commit leaves the files as before."""
    before = read(milestone["path"])
    save_milestone(milestone)
    regenerate()
    try:
        commit(message, [milestone["path"], PROGRESS])
    except Fail:
        write(milestone["path"], before)
        regenerate()
        git("add", "--", milestone["rel"], rel(PROGRESS))
        raise


def add_feature(milestone_id, feature_type, text, acceptance):
    require_main()
    milestone = find_milestone(milestone_id)
    if milestone["meta"]["status"] == "closed":
        fail(f"milestone {milestone_id} is closed")
    if feature_type not in FEATURE_TYPES:
        fail("the type must be new, update or refactor")
    check_text(text, TEXT_LIMITS["feature"][1], "the feature text")
    if not parse_check(acceptance):
        fail("the acceptance must be 'TEST <name> passes', 'COMMAND <name> passes' or 'MANUAL <name>'")
    check_package.warn_manual([acceptance])
    feature_id = next_id("F", [row["ID"] for row in milestone["features"]])
    milestone["features"].append(
        {"ID": feature_id, "Feature": text, "Type": feature_type, "Acceptance": acceptance, "Plans": "", "State": "open"}
    )
    commit_milestone(milestone, f"Feature added: {milestone_id} {feature_id}")
    print(f"added {milestone_id} {feature_id}")


def require_milestone():
    require_main()
    milestone = open_milestone()
    if not milestone:
        fail("no open milestone, run milestone-create")
    require_branch()
    return milestone


def section_span(lines, heading, name):
    if f"## {heading}" not in lines:
        fail(f"{name}: the section '## {heading}' is missing")
    start = lines.index(f"## {heading}") + 1
    end = next((index for index in range(start, len(lines)) if lines[index].startswith("## ")), len(lines))
    return start, end


def replace_section(milestone, heading, body):
    lines = milestone["text"].split("\n")
    start, end = section_span(lines, heading, milestone["rel"])
    tail = lines[end:]
    lines = lines[:start] + body + ([""] if tail else []) + tail
    milestone["text"] = "\n".join(lines).rstrip("\n") + "\n"
    save_milestone(milestone)
    commit(f"Milestone updated: {milestone['id']}", [milestone["path"]])


def set_goal(text):
    milestone = require_milestone()
    check_text(text, 60, "the goal")
    replace_section(milestone, "Goal", [text])
    print(f"goal set {milestone['id']}")


def out_of_scope(action, item):
    milestone = require_milestone()
    check_text(item, 20, "the item")
    lines = milestone["text"].split("\n")
    start, end = section_span(lines, "Out of scope", milestone["rel"])
    items = [line[2:] for line in lines[start:end] if line.startswith("- ")]
    if action == "add":
        if item in items:
            fail(f"'{item}' is already out of scope")
        items.append(item)
    else:
        if item not in items:
            fail(f"'{item}' is not in the out of scope list of {milestone['id']}")
        items.remove(item)
    replace_section(milestone, "Out of scope", [f"- {entry}" for entry in items])
    print(f"out of scope {action} {milestone['id']}")


def drop_feature(feature_id, reason):
    """Drops a feature on a decision of the user. The row keeps its acceptance; the record holds the old state and
    the reason."""
    milestone = require_milestone()
    check_text(reason, RECORD_WORDS, "the reason")
    for row in milestone["features"]:
        if row["ID"] == feature_id:
            if row["State"] not in ("open", "in progress"):
                fail(f"{feature_id} has state {row['State']}")
            old = row["State"]
            row["State"] = "dropped"
            add_milestone_record(milestone, "feature dropped", feature_id, "old:", old, "new:", "dropped", reason)
            commit_milestone(milestone, f"Feature dropped: {milestone['id']} {feature_id} {reason}\n\nState: {old} -> dropped")
            print(f"dropped {milestone['id']} {feature_id}")
            return
    fail(f"{feature_id} is not in the feature table of {milestone['id']}")


def changeable_feature(milestone, feature_id, text, held):
    """The row of an open feature that takes the new text. `held` maps each feature id of an active plan to the plan."""
    check_text(text, TEXT_LIMITS["feature"][1], "the feature text")
    row = next((row for row in milestone["features"] if row["ID"] == feature_id), None)
    if not row:
        fail(f"{feature_id} is not in the feature table of {milestone['id']}")
    if feature_id in held:
        fail(f"the active plan {held[feature_id]} holds {feature_id}")
    if row["State"] != "open":
        fail(f"{feature_id} has state {row['State']}, only an open feature takes a new text")
    if row["Feature"] == text:
        fail(f"{feature_id} has this text")
    return row


def change_feature(milestone, row, text):
    old = row["Feature"]
    row["Feature"] = text
    add_milestone_record(milestone, "feature changed", row["ID"], "old:", old, "new:", text)


def set_feature(feature_id, text, answer):
    """Changes the text of an open feature without an active plan on a decision of the user. The record keeps the old
    and the new text."""
    milestone = require_milestone()
    text = " ".join(text.split())
    held = {item: plan["id"] for plan in active_plans() for item in plan["ids"] if plan["meta"]["milestone"] == milestone["id"]}
    row = changeable_feature(milestone, feature_id, text, held)
    if not ask(f"Change the text of {feature_id} from '{row['Feature']}' to '{text}': did the user approve it?", answer):
        fail("the user did not approve the new text")
    change_feature(milestone, row, text)
    commit_milestone(milestone, f"Feature changed: {milestone['id']} {feature_id}")
    print(f"changed {milestone['id']} {feature_id}")


BUG_EVIDENCE = re.compile(r"^(none|evidence/M\d{3}-B\d{2}\.\w+)$")


def bug_errors(milestone, row, all_milestones, new_evidence=None):
    """The errors of a bug row. `new_evidence` is the evidence file that the add command writes with the row."""
    errors = []
    evidence = row.get("Evidence", "")
    if evidence and not BUG_EVIDENCE.match(evidence):
        errors.append(f"{row['ID']}: the evidence must be empty, 'none' or 'evidence/<milestone>-<bug>.<extension>'")
    elif evidence.startswith("evidence/") and not (new_evidence or (MILESTONES / evidence).is_file()):
        errors.append(f"{row['ID']}: the evidence file docs/milestones/{evidence} does not exist")
    low, high = TEXT_LIMITS["bug"]
    if not low <= words(row["Bug"]) <= high:
        errors.append(f"{row['ID']}: the bug text must have {low} to {high} words")
    feature = row["Feature"]
    if feature:
        match = re.fullmatch(r"(?:(M\d{3})-)?(F\d{2})", feature)
        owner = None
        if match:
            owner = next((m for m in all_milestones if m["id"] == (match.group(1) or milestone["id"])), None)
        if not owner or match.group(2) not in [item["ID"] for item in owner["features"]]:
            errors.append(f"{row['ID']}: the feature '{feature}' does not exist")
    source = row["Source"]
    match = re.fullmatch(r"(M\d{3}-P\d{3}) N\d{2}", source)
    if source != "user" and not (match and match.group(1) in [plan["id"] for plan in plans()]):
        errors.append(f"{row['ID']}: the source must be 'user' or a plan id with a problem id")
    if not parse_check(row["Acceptance"]):
        errors.append(f"{row['ID']}: the acceptance must be 'TEST <name> passes', 'COMMAND <name> passes' or 'MANUAL <name>'")
    cause = row.get("Cause", "")
    match = re.fullmatch(rf"(user|{RESEARCH_ID}) (\S.*)", cause)
    if cause and not (match and words(match.group(2)) <= 20):
        errors.append(f"{row['ID']}: the cause must be empty, or 'user <cause>' or '<research id> <cause>' with max 20 words")
    elif match and match.group(1) != "user" and not list((MILESTONES.parent / "research").glob(f"{match.group(1)}-*.md")):
        errors.append(f"{row['ID']}: the research file {match.group(1)} of the cause does not exist")
    return errors


def next_bug_id(milestone):
    used = [row["ID"] for row in milestone["bugs"]]
    for plan in plans():
        if plan["meta"]["milestone"] == milestone["id"] and plan["field"] == "bugs":
            used += plan["ids"]
    code, output = shell(["git", "log", "--all", "--format=%s", f"--grep=^Bug reported: {milestone['id']} B"])
    if code == 0:
        used += re.findall(r"B\d{2}$", output, re.M)
    return next_id("B", used)


def problem_evidence(source):
    """The evidence file of the review problem that a bug source names, or None."""
    match = re.fullmatch(r"(M\d{3}-P\d{3}) (N\d{2})", source)
    if not match:
        return None
    plan = next((item for item in plans() if item["id"] == match.group(1)), None)
    if not plan:
        return None
    row = next((item for item in Problems(plan).rows if item["ID"] == match.group(2)), None)
    return plan["dir"] / row["Evidence"] if row and row.get("Evidence") else None


def bug_evidence(milestone, bug_id, source, evidence):
    """The Evidence cell of a new bug, the file that it links and the bytes of that file. The evidence of a review
    problem goes along; a bug without it names a file or `none`."""
    linked = problem_evidence(source)
    if linked:
        if evidence not in (None, rel(linked)):
            fail(f"D411: the problem {source} links {rel(linked)}. Leave --evidence out, the tool copies that file")
        origin = linked
    elif evidence is None:
        fail("D411: name the log or the reproduction of the bug with --evidence <file>, or --evidence none when nobody can reproduce it")
    elif evidence == "none":
        return "none", None, None
    else:
        origin = evidence_source(evidence)
    target = MILESTONES / "evidence" / f"{milestone['id']}-{bug_id}{origin.suffix or '.txt'}"
    if target.exists():
        fail(f"D411: {rel(target)} exists already")
    return f"evidence/{target.name}", target, evidence_data(origin)


def setup_acceptance_error(acceptance, project_data):
    """The refusal of a bug acceptance that runs the selftest of a setup tool: a problem of a setup file becomes a
    setup finding, not a bug."""
    check = parse_check(acceptance)
    if not check or check[0] != "COMMAND":
        return None
    command = project_data.get("commands", {}).get(check[1], "")
    if check[1].endswith("_selftest") and re.search(r"(?:^|\s)-m\s+tools\.\w+", command):
        return f"D412: the acceptance {acceptance} runs the selftest of a setup tool. Use setup-finding"
    return None


def add_bug(text, feature, source, acceptance, cause="", evidence=None):
    error = setup_acceptance_error(acceptance, load_project())
    if error:
        fail(error)
    milestone = require_milestone()
    bug_id = next_bug_id(milestone)
    cell, target, data = bug_evidence(milestone, bug_id, source, evidence)
    row = {"ID": bug_id, "Bug": text, "Feature": feature, "Source": source, "Acceptance": acceptance, "Cause": " ".join(cause.split()), "Evidence": cell}
    errors = bug_cell_errors(row) or bug_errors(milestone, row, milestones(), target)
    if errors:
        fail("\n".join(errors))
    check_package.warn_manual([acceptance])
    before = read(milestone["path"])
    milestone["bugs"].append(row)
    save_milestone(milestone)
    regenerate()
    paths = [milestone["path"], PROGRESS]
    if target:
        write_bytes(target, data)
        paths.append(target)
    try:
        commit(f"Bug reported: {milestone['id']} {row['ID']}", paths)
    except Fail:
        write(milestone["path"], before)
        if target:
            target.unlink(missing_ok=True)
        regenerate()
        git("add", "-A", "--", *[rel(path) for path in paths], check=False)
        raise
    print(f"reported {milestone['id']} {row['ID']}")


def remove_bug(milestone, bug_id):
    rows = [row for row in milestone["bugs"] if row["ID"] == bug_id]
    if not rows:
        fail(f"{bug_id} is not in the Bugs table of {milestone['id']}")
    milestone["bugs"].remove(rows[0])
    save_milestone(milestone)
    return rows[0]


def drop_bug(bug_id, reason):
    milestone = require_milestone()
    check_text(reason, RECORD_WORDS, "the reason")
    row = remove_bug(milestone, bug_id)
    add_milestone_record(milestone, "bug dropped", bug_id, "old:", "open", "new:", "dropped", reason)
    save_milestone(milestone)
    paths = [milestone["path"], PROGRESS]
    # the plan in close holds its folder in this work tree; a plan in a worktree records the drop at its next sync
    plan = active_plan()
    if plan and bug_id in plan["ids"] and bug_id not in plan["meta"]["done"] and bug_id not in withdrawn(plan):
        problems = Problems(plan)
        problems.record("bug verified withdrawn", bug_id)
        problems.save()
        paths.append(problems.path)
    regenerate()
    commit(f"Bug dropped: {milestone['id']} {bug_id} {reason}\n\nOld row: {row['Bug']}", paths)
    print(f"dropped {milestone['id']} {bug_id}")


SAMPLE_OLD = "Save a route to a file"
SAMPLE_NEW = "Save a route with its waypoint notes to a file"


def sample_milestone():
    text = "# M003 Route planning\n\n## Goal\nThe user saves a route.\n"
    states = {"F01": "open", "F02": "open", "F03": "in progress"}
    features = [{"ID": key, "Feature": SAMPLE_OLD, "Type": "new", "Acceptance": "TEST route_save passes", "Plans": "", "State": state} for key, state in states.items()]
    return {"id": "M003", "rel": "M003-route-planning.md", "text": text, "features": features, "records": []}


def refused(function, *args):
    """The message of a refusal of the call, or None when the call passes."""
    try:
        function(*args)
    except Fail as error:
        return str(error)
    return None


def feature_cases():
    errors = []
    milestone = sample_milestone()
    held = {"F02": "M003-P002"}
    change_feature(milestone, changeable_feature(milestone, "F01", SAMPLE_NEW, held), SAMPLE_NEW)
    records = record_lines(milestone["text"], milestone["rel"], MILESTONE_RECORD_TYPES)
    wanted = {"type": "feature changed", "ids": ["F01", "old:", *SAMPLE_OLD.split(), "new:", *SAMPLE_NEW.split()], "date": today()}
    if milestone["features"][0]["Feature"] != SAMPLE_NEW or records != [wanted]:
        errors.append(f"set-feature of an open feature: the records are {records}")
    message = refused(changeable_feature, milestone, "F02", SAMPLE_NEW, held)
    if not message or "M003-P002" not in message:
        errors.append(f"set-feature of a feature with an active plan: {message}")
    message = refused(changeable_feature, milestone, "F03", SAMPLE_NEW, held)
    if not message or "in progress" not in message:
        errors.append(f"set-feature of a feature in progress: {message}")
    message = refused(changeable_feature, milestone, "F01", "Save a route within \u00b15 meters", held)
    if not message or "\u00b1" not in message:
        errors.append(f"set-feature with a plus-minus sign: {message}")
    message = refused(changeable_feature, milestone, "F01", " ".join(["word"] * (RECORD_WORDS + 1)), held)
    if not message or f"{RECORD_WORDS} words" not in message:
        errors.append(f"set-feature with {RECORD_WORDS + 1} words: {message}")
    return errors, 5


def text_cases():
    errors = []
    sign = chr(0xB1)
    for limit, name in ((12, "the feature text"), (12, "the reason"), (60, "the goal")):
        message = refused(check_text, f"Save a route within {sign}5 meters", limit, name)
        if not message or name not in message or sign not in message:
            errors.append(f"{name} with a plus-minus sign: {message}")
    message = refused(check_text, "Save a route within +-5 meters", 12, "the feature text")
    if message:
        errors.append(f"the feature text in ASCII: {message}")
    row = {"ID": "B01", "Bug": f"Route drifts by {sign}5 meters", "Feature": "", "Source": "user", "Acceptance": "TEST route_save passes", "Cause": ""}
    found = bug_cell_errors(row)
    if len(found) != 1 or "Bug" not in found[0] or sign not in found[0]:
        errors.append(f"add-bug with a plus-minus sign: {found}")
    found = bug_cell_errors({**row, "Bug": "Route drifts by +-5 meters"})
    if found:
        errors.append(f"add-bug in ASCII: {found}")
    return errors, 6


def cause_cases():
    """The cause of a bug takes a research id of both forms, and a file of that id must exist."""
    errors = []
    milestone = sample_milestone()
    row = {"ID": "B01", "Bug": "Route drifts", "Feature": "", "Source": "user", "Acceptance": "TEST route_save passes"}
    # a research file of this repository stands for the cause with a file; a copy without research skips that case
    names = sorted(path.name for path in (MILESTONES.parent / "research").glob("*.md"))
    known = next((match.group(0) for match in (re.match(RESEARCH_ID, name) for name in names) if match), None)
    cases = (("M003-P002-R01 the cause", "does not exist"), ("M003-R01 the cause", "does not exist"), ("R51 the cause", "must be empty"))
    if known:
        cases = ((f"{known} the cause", None), *cases)
    for cause, wanted in cases:
        found = bug_errors(milestone, {**row, "Cause": cause}, [milestone])
        if (wanted is None and found) or (wanted and (len(found) != 1 or wanted not in found[0])):
            errors.append(f"the cause '{cause}': {found}")
    return errors, len(cases)


def evidence_cases():
    """A milestone file from before the Evidence column reads with an empty cell; a new bug of the user names its
    evidence or `none`; the cell links a file of the evidence folder of the milestones."""
    milestone = sample_milestone()
    text = "## Bugs\n| ID | Bug | Feature | Source | Acceptance | Cause |\n|---|---|---|---|---|---|\n| B01 | Route drifts | | user | TEST route_save passes | |\n"
    rows = read_table(text, "Bugs", BUG_HEADER, "sample", OLD_BUG_HEADERS)
    errors = [] if rows[0]["Evidence"] == "" and rows[0]["Acceptance"] == "TEST route_save passes" else [f"a bug table without the Evidence column: {rows}"]
    message = refused(bug_evidence, milestone, "B02", "user", None)
    if not message or "D411" not in message:
        errors.append(f"a bug of the user without --evidence: {message}")
    if bug_evidence(milestone, "B02", "user", "none") != ("none", None, None):
        errors.append("a bug of the user with --evidence none")
    row = {**rows[0], "ID": "B02"}
    for value, new, wanted in (
        ("none", None, None),
        ("evidence/M003-B02.txt", MILESTONES / "evidence" / "M003-B02.txt", None),
        ("evidence/M003-B99.txt", None, "does not exist"),
        ("tmp/logs/run.txt", None, "must be empty"),
    ):
        found = bug_errors(milestone, {**row, "Evidence": value}, [milestone], new)
        if (wanted is None and found) or (wanted and (len(found) != 1 or wanted not in found[0])):
            errors.append(f"the bug evidence {value}: {found}")
    return errors, 7


def overview_cases():
    states = {"F05": "migrated", "F02": "in progress", "F04": "dropped", "F01": "done", "F03": "open"}
    lines = feature_lines([{"ID": key, "State": state} for key, state in states.items()])
    wanted = "".join(FEATURE_MARKS[state] for state in ("done", "in progress", "open", "dropped", "migrated"))
    errors = [] if lines[0] == "Features:" and lines[1] == wanted else [f"the feature lines of one feature per state: {lines[:2]!r}, expected 'Features:' and {wanted!r}"]
    if any(mark not in lines[2] for mark in FEATURE_MARKS.values()) or lines[2].partition("  ")[2] != "(F) feature (B) fix":
        errors.append(f"the legend line misses a mark: {lines[2]!r}")
    milestone = {"id": "M003", "name": "route-planning", "text": "# M003 Route planning\n"}
    if milestone_line(milestone) != "Current Milestone: M003 Route planning":
        errors.append("the overview must show the milestone id and title")
    if milestone_line({**milestone, "text": ""}) != "Current Milestone: M003 route-planning":
        errors.append("the overview must show the milestone name when the title is missing")
    for args, wanted in (
        (("P001", "feature", 2, 3, False), f"P001 (F):  66% {FILLED * 2}{EMPTY}"),
        (("P002", "fix", 4, 4, True), f"P002 (B): 100% {FILLED * 4} (closed)"),
        (("P003", "refactor", 0, 0, False), "P003 (F):   0% "),
    ):
        if plan_line(*args) != wanted:
            errors.append(f"the plan line of {args}: {plan_line(*args)!r}, expected {wanted!r}")
    current = {**milestone, "meta": {"status": "open"}}
    drafts = [{"id": name, "meta": {"status": "draft"}, "text": "", "name": "later"} for name in ("M005", "M004")]
    states = {"P001": "in progress", "P002": "closed", "P003": "draft", "P004": "blocked"}
    found = [{"id": f"M003-{name}", "meta": {"milestone": "M003", "status": state}, "text": f"# M003-{name} Research {name}"} for name, state in states.items()]
    found.append({**found[0], "id": "M003-P005", "archived": True})
    expected = ["M003 (open) Route planning", "- P001 (open) Research P001", "- P003 (draft) Research P003", "- P004 (blocked) Research P004", "M005 (draft) later", "M004 (draft) later"]
    if milestone_lines(current, drafts, found) != expected:
        errors.append(f"the milestone list must show each open and draft plan with its state, no closed plan, and preserve draft order: {milestone_lines(current, drafts, found)}")
    if milestone_lines(None, drafts, []) != expected[4:] or milestone_lines(None, [], []) != ["No open or draft milestones."]:
        errors.append("the milestone list must handle drafts alone and an empty project")
    return errors, 9


def setup_acceptance_cases():
    commands = {"commands": {"step_close_selftest": "python -m tools.step_close selftest", "perf_selftest": "python -m project_tools.perf selftest"}}
    errors = []
    if not setup_acceptance_error("COMMAND step_close_selftest passes", commands):
        errors.append("a bug acceptance that runs the selftest of a setup tool must refuse")
    for acceptance in ("COMMAND perf_selftest passes", "TEST route_save passes"):
        if setup_acceptance_error(acceptance, commands):
            errors.append(f"the bug acceptance {acceptance} must pass")
    return errors, 3


def selftest(modes):
    from tools.recovery_test import MODES, recovery_cases

    if any(mode not in (*MODES, "units") for mode in modes):
        fail("usage: python -m tools.progress selftest [units | " + " | ".join(MODES) + "] ...")
    errors, count = [], 0
    units = (feature_cases, text_cases, cause_cases, evidence_cases, overview_cases, setup_acceptance_cases) if not modes or "units" in modes else ()
    for cases in (*units, lambda: recovery_cases([mode for mode in modes if mode != "units"] if modes else MODES)):
        found, number = cases()
        errors += found
        count += number
    if errors:
        fail("progress selftest failed:\n" + "\n".join(errors))
    print(f"progress selftest passed: {count} checks")


def run(args):
    answer = take_option(args, "--answer")
    evidence = take_option(args, "--evidence")
    command = args[0] if args else ""
    rest = args[1:]
    if command == "selftest":
        selftest(rest)
    elif command == "":
        regenerate()
        errors = check_errors()
        if errors:
            fail("\n".join(errors))
        print("progress ok")
    elif command == "check":
        errors = check_errors()
        if errors:
            fail("\n".join(errors))
        print("progress ok")
    elif command == "status":
        status()
    elif command == "milestones" and not rest:
        print(*milestone_lines(open_milestone(), draft_order(milestones()), [branch_state(plan) for plan in plans()]), "", *overview_lines(), sep="\n")
    elif command == "overview" and not rest:
        print(*overview_lines(), sep="\n")
    elif command == "add-feature" and len(rest) == 4:
        add_feature(*rest)
    elif command == "drop-feature" and len(rest) == 1:
        drop_feature(rest[0], user_reason(answer, f"Drop {rest[0]}: what is the reason of the user?"))
    elif command == "set-feature" and len(rest) == 2:
        set_feature(*rest, answer)
    elif command == "set-goal" and len(rest) == 1:
        set_goal(rest[0])
    elif command == "out-of-scope" and len(rest) == 2 and rest[0] in ("add", "remove"):
        out_of_scope(*rest)
    elif command == "add-bug" and len(rest) in (4, 5):
        add_bug(*rest, evidence=evidence)
    elif command == "fix-bug" and len(rest) == 1:
        from tools import plan_close

        plan_close.fix_one(rest[0])
    elif command == "drop-bug" and len(rest) == 1:
        drop_bug(rest[0], user_reason(answer, f"Drop {rest[0]}: what is the reason of the user?"))
    else:
        fail(
            "usage: python -m tools.progress [check | status | milestones | overview | selftest"
            ' | add-feature <milestone> <new|update|refactor> "<text>" "<acceptance>"'
            ' | drop-feature <feature> --answer "<reason of the user>"'
            ' | set-feature <feature> "<text>" --answer yes|no'
            ' | set-goal "<text>" | out-of-scope <add|remove> "<item>"'
            ' | add-bug "<text>" "<feature or empty>" "<source>" "<acceptance>" ["<cause>"] [--evidence <file|none>]'
            ' | fix-bug <bug> | drop-bug <bug> --answer "<reason of the user>"]'
        )


if __name__ == "__main__":
    main(run)
