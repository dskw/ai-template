import os
import re
from pathlib import Path

from tools._lib import (
    BUG_HEADER,
    FEATURE_HEADER,
    FIX_HEADER,
    MILESTONE_RECORD_TYPES,
    OLD_BUG_HEADERS,
    OLD_STEP_HEADER,
    PROGRESS_HEADER,
    ROOT,
    STEP_HEADER,
    Fail,
    Problems,
    add_milestone_record,
    ask,
    clean_tree,
    commit,
    edit_files,
    edit_target,
    fail,
    find_milestone,
    git,
    load_milestone,
    load_plan,
    main,
    milestones,
    open_milestone,
    protected_changes,
    read_meta,
    read_table,
    record_lines,
    require_branch,
    require_main,
    require_plan,
    require_worktree,
    save_milestone,
    subjects,
    take_option,
    unclean,
    user_reason,
    write,
)

MILESTONE_ID = re.compile(r"M\d{3}")
# the frontmatter fields that only a state tool changes
PLAN_FIELDS = ("id", "milestone", "type", "status", "done", "closed")
MILESTONE_FIELDS = ("id", "name", "status", "created", "closed")


def step_base(problems, step_id):
    record = problems.last(("step started",), step_id)
    if not record:
        fail(f"step {step_id} was not started")
    return record["ids"][1]


def created_commit(plan, history=None):
    """The commit that created the plan, in `history`, the pairs of commit and subject, or in the log."""
    created = f"Plan created: {plan['id']}"
    if history is None:
        history = subjects()
    for commit_hash, subject in history:
        if subject == created:
            return commit_hash
    if history and plan.get("rel"):
        added, _, parents = git("log", "--format=%H %P", "--diff-filter=A", "-1", history[0][0], "--", f"{plan['rel']}/plan.md").partition(" ")
        if added:
            if not parents and "\nparent " in git("cat-file", "commit", added).partition("\n\n")[0]:
                fail(f"shallow history hides the start of {plan['id']}, get the full history before continuing")
            return added
    fail(f"the commit '{created}' is missing")


def close_base(plan):
    """The commit that the writes of the plan close follow: the squash commit of the plan."""
    merged = f"Plan merged: {plan['id']}"
    for commit_hash, subject in subjects():
        if subject == merged:
            return commit_hash
    fail(f"the commit '{merged}' is missing, run python -m tools.plan_close merge {plan['id']}")


def plan_state(text, progress_text, name):
    return {
        "meta": read_meta(text, name),
        "steps": read_table(text, "Steps", STEP_HEADER, name, OLD_STEP_HEADER),
        "fixes": read_table(text, "Fix steps", FIX_HEADER, name),
        "progress": read_table(progress_text, None, PROGRESS_HEADER, name),
    }


def milestone_state(text, name):
    return {
        "meta": read_meta(text, name),
        "features": read_table(text, "Features", FEATURE_HEADER, name),
        "bugs": read_table(text, "Bugs", BUG_HEADER, name, OLD_BUG_HEADERS),
        "records": record_lines(text, name, MILESTONE_RECORD_TYPES),
    }


def plan_change_errors(old, new, name):
    """The refused changes of an approved plan edit: a frontmatter field of the state, a complete step, a state in
    progress.md, and a new step without its open row."""
    errors = [f"{name}: the field '{key}' changed" for key in PLAN_FIELDS if old["meta"].get(key) != new["meta"].get(key)]
    old_steps = {step["Step"]: step for step in old["steps"] + old["fixes"]}
    new_steps = {step["Step"]: step for step in new["steps"] + new["fixes"]}
    old_rows = {row["Step"]: row for row in old["progress"]}
    new_rows = {row["Step"]: row for row in new["progress"]}
    for step_id, row in old_rows.items():
        if row["State"] == "complete" and (old_steps.get(step_id) != new_steps.get(step_id) or new_rows.get(step_id) != row):
            errors.append(f"{name}: the complete step {step_id} changed")
        elif step_id in new_rows and new_rows[step_id] != row:
            errors.append(f"{name}: the progress row of {step_id} changed, only the step tool writes a state")
    for step_id in new_steps:
        wanted = {"Step": step_id, "Feature": new_steps[step_id]["Feature"], "State": "open", "Evidence": "", "Round": ""}
        if step_id not in old_rows and new_rows.get(step_id) != wanted:
            errors.append(f"{name}: the new step {step_id} needs the row | {step_id} | {wanted['Feature']} | open | | | in progress.md")
    errors += [f"{name}: progress.md holds the row {step_id} without its step" for step_id in new_rows if step_id not in new_steps]
    return errors


def milestone_change_errors(old, new, name):
    """The refused changes of an approved milestone edit: a frontmatter field, a done feature, a removed row and a
    changed record. A drop goes through its progress command."""
    errors = [f"{name}: the field '{key}' changed" for key in MILESTONE_FIELDS if old["meta"].get(key) != new["meta"].get(key)]
    features = {row["ID"]: row for row in new["features"]}
    for row in old["features"]:
        if row["ID"] not in features:
            errors.append(f"{name}: the feature {row['ID']} is gone, drop it with python -m tools.progress drop-feature")
        elif row["State"] == "done" and features[row["ID"]] != row:
            errors.append(f"{name}: the done feature {row['ID']} changed")
    bugs = {row["ID"] for row in new["bugs"]}
    errors += [f"{name}: the bug {row['ID']} is gone, drop it with python -m tools.progress drop-bug" for row in old["bugs"] if row["ID"] not in bugs]
    if new["records"][: len(old["records"])] != old["records"]:
        errors.append(f"{name}: a record changed, only a tool writes a record")
    return errors


def edit_errors(target):
    """The errors of the files of an approved edit: the refused changes, then the lints of their form."""
    try:
        files = edit_files(target)
        if not files:
            return [f"{target} is no active plan and no milestone"]
        if MILESTONE_ID.fullmatch(target):
            from tools.milestone_create import validate

            name = files[0]
            milestone = load_milestone(ROOT / name)
            errors = milestone_change_errors(milestone_state(git("show", f"HEAD:{name}"), name), milestone, name)
            return errors + validate(milestone, milestones(), draft=False)
        from tools.plan_create import validate

        name, progress_name = files[:2]
        old = plan_state(git("show", f"HEAD:{name}"), git("show", f"HEAD:{progress_name}"), name)
        plan = load_plan((ROOT / name).parent)
        errors = plan_change_errors(old, plan, name)
        return errors + validate(plan, find_milestone(plan["meta"]["milestone"]), running=True)
    except Fail as error:
        return [str(error)]


def edit(target, answer):
    """Opens the plan file or the milestone file of `target` for the next commit. The record holds the reason of the
    user. The commit check validates the edit, and the next commit closes the files again."""
    require_branch()
    if target.replace("\\", "/").lower().startswith("docs/design/"):
        return design_edit(target.replace("\\", "/"), answer)
    if not clean_tree():
        fail(unclean())
    if MILESTONE_ID.fullmatch(target):
        require_main()
        milestone = open_milestone()
        if not milestone or milestone["id"] != target:
            fail(f"{target} is not the open milestone")
    else:
        plan = require_plan()
        if plan["id"] != target:
            fail(f"the active plan is {plan['id']}")
        require_worktree(plan["id"])
    reason = user_reason(answer, f"Why does the user approve an edit of {target}?")
    if MILESTONE_ID.fullmatch(target):
        add_milestone_record(milestone, "edit approved", *reason.split())
        save_milestone(milestone)
        path = milestone["path"]
    else:
        problems = Problems(plan)
        problems.record("edit approved", *reason.split())
        problems.save()
        path = problems.path
    commit(f"Approval recorded: {target} edit", [path], verify=False)
    print(f"edit approved: {' '.join(edit_files(target))} take the next commit, the commit check validates them")


def design_path(target):
    """The file or the folder under the design folder that an approved edit opens, or None for another path."""
    path = os.path.normpath(target).replace("\\", "/")
    inside = path.lower().startswith("docs/design/") and path == path.strip() and not re.search(r"[\x00-\x1f]", path)
    return path + ("/" if target.endswith("/") else "") if inside else None


def design_edit(target, answer):
    """Opens one file or one folder of the design until the first commit that changes it. The approval commit holds
    the reason of the user and the tree of its parent, so a change of the work tree and of the index stays as it is."""
    path = design_path(target)
    if not path:
        fail("a design edit names one file or one folder under docs/design/")
    reason = user_reason(answer, f"Why does the user approve a write of the agent to {path}?")
    subject = f"Approval recorded: {path} edit"
    git("update-ref", "-m", subject, "HEAD", git("commit-tree", "HEAD^{tree}", "-p", "HEAD", "-m", subject, "-m", reason))
    print(f"edit approved: {path} takes the writes of the agent until the first commit that changes it")


def design_cases():
    """The design guard through Git: a project in its initialization takes each write. After the commit of the bindings
    a write needs the approval, which holds beside an unclean tree and across a commit of another file, also for a path
    with a space. The first commit that changes the approved path ends it."""
    import subprocess
    import tempfile

    from tools import fixture

    errors = []
    author = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        name = root / "docs/design/route plan.md"

        def save(title, *names):
            for args in (["add", "--", *names], ["-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", "commit", "-qm", title]):
                subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)

        def expect(title, refused):
            result = fixture.call("tools.pre_write", "docs/design/route plan.md", cwd=root)
            if result.returncode != (2 if refused else 0):
                errors.append(f"{title}: exit code {result.returncode}, expected refused {refused}: {result.stderr}")

        fixture.share()
        subprocess.run(["git", "init", "-q", "-b", "main"], cwd=root, check=True)
        write(name, "Route\n")
        save("Design", "docs/design")
        expect("a design write before the commit of the bindings", False)
        write(root / "tools/project.toml", 'main_branch = "main"\n')
        save("Project initialized", "tools/project.toml")
        expect("a design write without an approval", True)
        write(root / "notes.txt", "open\n")
        result = fixture.call("tools.approve", "docs/design/route plan.md", "edit", "--answer", "The route plan needs the new stop", cwd=root, env=author)
        if result.returncode:
            errors.append(f"the approval of a design path beside an unclean tree: {result.stdout}{result.stderr}")
        expect("a design write after its approval", False)
        write(name, "Route with a stop\n")
        save("Notes", "notes.txt")
        expect("a design write after a commit of another file", False)
        save("Design changed", "docs/design")
        expect("a design write after the commit of the approved path", True)
        fixture.call("tools.approve", "docs/design/route plan.md", "edit", "--answer", "The route plan needs a second stop", cwd=root, env=author)
        expect("a design write after a second approval", False)
        write(root / "notes.txt", "closed\n")
        save("Step closed: M001-P001 S01", "notes.txt")
        expect("a design write after a step close that left the approved path unchanged", True)
    return errors


def selftest():
    """An approved edit opens the files of its target until the next commit, and the hook refuses them again after it.
    A changed complete step and a changed done feature are refused, a new open step is accepted."""
    from tools.pre_write import block_reason

    errors = []
    files = ["docs/plans/M001-P002-sample/plan.md", "docs/plans/M001-P002-sample/progress.md"]
    if edit_target("Approval recorded: M001-P002 edit") != "M001-P002" or edit_target("Approval recorded: M001-P002 S01"):
        errors.append("the approval commit of an edit")
    if block_reason(files[1], "write", files) is not None:
        errors.append("the hook refuses a write of an approved edit")
    if edit_target("Plan edited: M001-P002") is not None or block_reason(files[1], "write", []) is None:
        errors.append("the hook takes a write after the commit of the edit")
    if block_reason(files[1], "delete", files) is None:
        errors.append("the hook takes a delete of an approved edit")
    step = {"Step": "S01", "Feature": "F01", "Text": "Save the route", "Verification": "TEST route passes", "Dependencies": "none", "Tier": "deep"}
    row = {"Step": "S01", "Feature": "F01", "State": "complete", "Evidence": "evidence/S01.txt", "Round": "1"}
    old = {"meta": {"id": "M001-P002"}, "steps": [step], "fixes": [], "progress": [row]}
    found = plan_change_errors(old, {**old, "steps": [{**step, "Verification": "TEST other passes"}]}, "plan.md")
    if len(found) != 1 or "complete step S01" not in found[0]:
        errors.append(f"a changed complete step: {found}")
    open_row = {"Step": "S02", "Feature": "F01", "State": "open", "Evidence": "", "Round": ""}
    added = {**old, "steps": [step, {**step, "Step": "S02"}], "progress": [row, open_row]}
    found = plan_change_errors(old, added, "plan.md")
    if found:
        errors.append(f"a new open step: {found}")
    if not plan_change_errors(old, {**added, "progress": [row]}, "plan.md"):
        errors.append("a new step without its progress row")
    feature = {"ID": "F01", "Feature": "Save", "Type": "new", "Acceptance": "TEST route passes", "Plans": "M001-P002", "State": "done"}
    milestone = {"meta": {"id": "M001"}, "features": [feature], "bugs": [], "records": []}
    if not milestone_change_errors(milestone, {**milestone, "features": [{**feature, "Acceptance": "TEST other passes"}]}, "M001.md"):
        errors.append("a changed done feature")
    paths = [design_path(name) for name in ("docs/design/PROJECT.md", "docs/design/ui/", "docs/design/../rulesets/A.md", "docs/design/a b.md", "docs/design", "docs/design/a\nb.md")]
    if paths != ["docs/design/PROJECT.md", "docs/design/ui/", None, "docs/design/a b.md", None, None]:
        errors.append(f"the path of a design edit: {paths}")
    errors += design_cases()
    if errors:
        fail("approve selftest failed:\n" + "\n".join(errors))
    print("approve selftest passed: 17 checks")


def run(args):
    if args == ["selftest"]:
        return selftest()
    answer = take_option(args, "--answer")
    if len(args) == 2 and args[1] == "edit":
        return edit(args[0], answer)
    if len(args) != 2:
        fail('usage: python -m tools.approve <plan> <step|close> [--answer yes|no] | <plan, milestone or path under docs/design/> edit --answer "<reason of the user>" | selftest')
    plan = require_plan()
    if plan["id"] != args[0]:
        fail(f"the active plan is {plan['id']}")
    require_branch()
    if not clean_tree():
        fail(unclean())
    target = args[1]
    if target == "close":
        require_main()
    else:
        require_worktree(plan["id"])
    problems = Problems(plan)
    base = close_base(plan) if target == "close" else step_base(problems, target)
    touched = protected_changes(target, base)
    if not touched:
        print("no protected path changed, no approval is necessary")
        return
    question = f"Approve the changes of {plan['id']} {target} to the protected paths?\n" + "\n".join(touched)
    approved = ask(question, answer)
    problems.record("approved" if approved else "rejected", target, git("rev-parse", "--short=12", "HEAD"))
    problems.save()
    commit(f"Approval recorded: {plan['id']} {target}", [problems.path], verify=False)
    print(f"{'approved' if approved else 'rejected'} {plan['id']} {target}")


if __name__ == "__main__":
    main(run)
