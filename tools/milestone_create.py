import re

from tools import check_package, progress, project
from tools._lib import (
    FEATURE_TYPES,
    MILESTONE_FILE,
    MILESTONES,
    ROOT,
    TEXT_LIMITS,
    any_match,
    commit,
    fail,
    find_milestone,
    git,
    git_ok,
    load_project,
    main,
    missing_command,
    milestone_branch,
    parked_subject,
    milestones,
    next_id,
    open_milestone,
    parse_check,
    plans,
    read,
    rel,
    require_branch,
    require_main,
    save_milestone,
    section,
    today,
    tool_git,
    words,
    write,
)

TEMPLATE = """---
id: {id}
name: {name}
status: draft
created: {date}
closed:
---
# {id} {title}

## Goal

## Features
| ID | Feature | Type | Acceptance | Plans | State |
|---|---|---|---|---|---|

## Bugs
| ID | Bug | Feature | Source | Acceptance | Cause | Evidence |
|---|---|---|---|---|---|---|

## Out of scope
"""


def validate(milestone, all_milestones, draft=True):
    """The lint errors of a milestone file. An open milestone keeps its ids, states and plans, so only a draft has
    them checked."""
    errors = []
    name = milestone["rel"]
    if not section(milestone["text"], "Goal"):
        errors.append(f"{name}: the Goal section is empty")
    if section(milestone["text"], "Out of scope") is None:
        errors.append(f"{name}: the section '## Out of scope' is missing")
    if not milestone["features"] and not milestone["bugs"]:
        errors.append(f"{name}: a milestone needs one feature or one bug")
    for number, row in enumerate(milestone["features"], 1):
        if draft and row["ID"] != f"F{number:02d}":
            errors.append(f"{name}: feature row {number} must have the id F{number:02d}")
        low, high = TEXT_LIMITS["feature"]
        if not low <= words(row["Feature"]) <= high:
            errors.append(f"{name}: {row['ID']}: the feature text must have {low} to {high} words")
        if row["Type"] not in FEATURE_TYPES:
            errors.append(f"{name}: {row['ID']}: Type must be new, update or refactor")
        if not parse_check(row["Acceptance"]):
            errors.append(f"{name}: {row['ID']}: the acceptance must be 'TEST <name> passes', 'COMMAND <name> passes' or 'MANUAL <name>'")
        if draft and (row["Plans"] or row["State"] != "open"):
            errors.append(f"{name}: {row['ID']}: Plans must be empty and State must be open")
    for number, row in enumerate(milestone["bugs"], 1):
        if draft and row["ID"] != f"B{number:02d}":
            errors.append(f"{name}: bug row {number} must have the id B{number:02d}")
        errors += [f"{name}: {error}" for error in progress.bug_errors(milestone, row, all_milestones)]
    check_package.warn_manual(row["Acceptance"] for row in milestone["features"] + milestone["bugs"] if row.get("State") not in ("dropped", "migrated"))
    return errors


def drafts():
    """The drafts in the order in which they open: the draft rows of PROGRESS.md, top to bottom."""
    return progress.draft_order(milestones())


def find_draft(milestone_id):
    for milestone in drafts():
        if milestone["id"] == milestone_id:
            return milestone
    fail(f"{milestone_id} is no draft milestone")


def draft(name):
    if project.errors():
        fail("not initialized, run project-init")
    if not MILESTONE_FILE.match(f"M000-{name}.md"):
        fail("the name must have lower case letters, digits and hyphens")
    require_branch()
    milestone_id = next_id("M", [m["id"] for m in milestones()], 3)
    path = MILESTONES / f"{milestone_id}-{name}.md"
    title = name.replace("-", " ").capitalize()
    write(path, TEMPLATE.format(id=milestone_id, name=name, date=today(), title=title))
    print(f"draft: {rel(path)}")


def save(milestone_id):
    """Validates a draft and commits it. A draft stays editable, and each of its commits goes through this command."""
    milestone = find_draft(milestone_id)
    require_branch()
    errors = validate(milestone, milestones())
    if errors:
        fail("\n".join(errors))
    for row in milestone["features"]:
        name = missing_command(row["Acceptance"])
        if name:
            print(f"warning: {row['ID']}: the command {name} has no binding in [commands] of tools/project.toml. Run project-update before the first plan of the feature")
    git("add", "--", milestone["rel"])
    progress.regenerate()
    if commit(f"Milestone drafted: {milestone_id}", [milestone["path"], progress.PROGRESS]):
        print(f"Milestone drafted: {milestone_id}")
    else:
        print(f"no change in the draft {milestone_id}")


def parked_branch(name):
    """Whether a branch of that name exists and its last commit parked a milestone."""
    if not git_ok("rev-parse", "--verify", "--quiet", f"refs/heads/{name}"):
        return False
    if not parked_subject(git("log", "-1", "--format=%s", name, "--")):
        fail(f"the branch {name} exists and holds no parked milestone. Check it, then delete or rename it")
    return True


def open_draft(milestone_id=None):
    """Opens a committed draft, by default the first draft in the order of PROGRESS.md. It creates the milestone
    branch from the main branch and sets the status `open`. A parked milestone returns on its kept branch."""
    if milestone_id is None:
        if not drafts():
            fail("no draft milestone")
        milestone_id = drafts()[0]["id"]
    milestone = find_draft(milestone_id)
    current = open_milestone()
    if current:
        fail(f"milestone {current['id']} is open. One milestone is open at a time")
    main_branch = load_project()["main_branch"]
    require_branch(main_branch)
    if not git_ok("cat-file", "-e", f"HEAD:{milestone['rel']}") or git("status", "--porcelain", "--", milestone["rel"]):
        fail(f"the draft has changes without a commit, run python -m tools.milestone_create commit {milestone_id}")
    name = milestone_branch(milestone)
    parked = parked_branch(name)
    errors = validate(milestone, milestones(), draft=not parked)
    if errors:
        fail("\n".join(errors))
    if parked:
        # park merged the branch into the main branch, so the branch takes all later work of the main branch
        if not git_ok("merge-base", "--is-ancestor", name, main_branch):
            fail(f"the branch {name} holds commits that {main_branch} lacks. Merge it into {main_branch} first, then open {milestone_id} again")
        git("checkout", "-q", name)
        git("merge", "-q", "--ff-only", main_branch)
        milestone = find_milestone(milestone_id)
    else:
        git("checkout", "-b", name)
    milestone["meta"]["status"] = "open"
    save_milestone(milestone)
    progress.regenerate()
    commit(f"Milestone created: {milestone_id}")
    print(f"Milestone created: {milestone_id}")


def park(milestone_id):
    """Returns the open milestone to `draft`. It needs no plan of the milestone, active or archived. The main branch
    gets each commit of the branch by a merge, the branch stays, and the parked milestone becomes the first draft."""
    milestone = open_milestone()
    if not milestone or milestone["id"] != milestone_id:
        fail(f"{milestone_id} is not the open milestone")
    name = milestone_branch(milestone)
    require_branch(name)
    if git("status", "--porcelain"):
        fail("the work tree has changes without a commit, commit or discard them first")
    held = [plan["id"] for plan in plans() if plan["meta"]["milestone"] == milestone_id]
    if held:
        fail(f"the plans {' '.join(held)} belong to {milestone_id}. Only a milestone without any plan, active or archived, can park")
    main_branch = load_project()["main_branch"]
    # the branch takes the main branch first, so the merge into the main branch meets no conflict
    if not git_ok("merge", "-q", "--no-edit", main_branch):
        git("merge", "--abort", check=False)
        fail(f"the merge of {main_branch} into {name} has a conflict. Merge it by hand, then park again")
    milestone = find_milestone(milestone_id)
    order = [milestone_id] + [item for item in progress.stored_order() if item != milestone_id]
    milestone["meta"]["status"] = "draft"
    save_milestone(milestone)
    progress.regenerate(order)
    commit(f"Milestone parked: {milestone_id}")
    git("checkout", "-q", main_branch)
    tool_git("merge", "-q", "--no-ff", "-m", f"Milestone parked: {milestone_id}", name)
    print(f"Milestone parked: {milestone_id}. It is the first draft and opens next. The branch {name} stays. Now on {main_branch}")


def order(ids):
    """Sets the opening order of all drafts: the order of their rows in PROGRESS.md."""
    require_branch()
    everything = {m["id"]: m for m in milestones()}
    for item in ids:
        found = everything.get(item)
        if not found:
            fail(f"{item} is no milestone")
        if found["archived"] or found["meta"]["status"] != "draft":
            fail(f"{item} is {'archived' if found['archived'] else found['meta']['status']}. Only drafts have an order")
    duplicates = sorted({item for item in ids if ids.count(item) > 1})
    if duplicates:
        fail(f"duplicate id: {' '.join(duplicates)}")
    missing = [m["id"] for m in drafts() if m["id"] not in ids]
    if missing:
        fail(f"the list lacks the drafts {' '.join(missing)}. Name all drafts: {' '.join(m['id'] for m in drafts())}")
    tracked = set(git("ls-files", "--", rel(MILESTONES)).splitlines())
    loose = [item for item in ids if everything[item]["rel"] not in tracked]
    if loose:
        fail(f"the drafts {' '.join(loose)} have no commit, run python -m tools.milestone_create commit <id>")
    progress.regenerate(ids)
    if commit(f"Milestone order set: {' '.join(ids)}", [progress.PROGRESS]):
        print(f"drafts open in this order: {' '.join(ids)}")
    else:
        print("the order is unchanged")


# the places beside the milestone files whose tracked Markdown files can name a draft, and the records in them that keep their text
RENUMBER_SCOPE = ["docs/research", "docs/memories", "docs/MEMORY.md", "docs/ARCHITECTURE.md", "docs/IDEAS.md", "docs/design", "docs/plans"]
RENUMBER_KEPT = ["docs/plans/archive/**", "docs/plans/*/evidence/**"]


def renumber():
    """Gives the drafts their own ids in the opening order. It renames each draft file and rewrites each mention of
    a changed id in the tracked Markdown files of `RENUMBER_SCOPE`, the drafts and the open milestone file. An open or
    closed milestone keeps its id, and a closed or archived record keeps its text."""
    require_branch()
    found = drafts()
    ids = {old["id"]: new for old, new in zip(found, sorted(m["id"] for m in found)) if old["id"] != new}
    if not ids:
        print("the draft ids follow the opening order")
        return
    if git("status", "--porcelain", "--", rel(MILESTONES), *RENUMBER_SCOPE):
        fail(f"these places have changes without a commit, commit or discard them first: {rel(MILESTONES)} {' '.join(RENUMBER_SCOPE)}")
    branches = [milestone_branch(m) for m in found if m["id"] in ids and parked_branch(milestone_branch(m))]

    def swap(text):
        return re.sub(r"\bM\d{3}\b", lambda match: ids.get(match.group(), match.group()), text)

    current = open_milestone()
    tracked = git("ls-files", "--", *RENUMBER_SCOPE).splitlines()
    names = [m["rel"] for m in found + ([current] if current else [])] + [name for name in tracked if name.endswith(".md") and not any_match(name, RENUMBER_KEPT)]
    texts = {name: read(ROOT / name) for name in names}
    texts = {name: text for name, text in texts.items() if swap(name) != name or swap(text) != text}
    for name in texts:
        (ROOT / name).unlink()
    for name, text in texts.items():
        write(ROOT / swap(name), swap(text))
    git("add", "--", *map(swap, texts))
    progress.regenerate(sorted(m["id"] for m in found))
    commit(f"Milestones renumbered: {' '.join(m['id'] for m in found)}", [progress.PROGRESS, *(ROOT / name for name in {*texts, *map(swap, texts)})])
    for name in branches:
        git("branch", "-q", "-m", name, swap(name))
    print("Milestones renumbered: " + " ".join(f"{old} to {new}" for old, new in ids.items()))


def remove(milestone_id):
    milestone = find_draft(milestone_id)
    require_branch()
    tracked = git_ok("cat-file", "-e", f"HEAD:{milestone['rel']}")
    if not tracked:
        git("rm", "-q", "--cached", "--ignore-unmatch", "--", milestone["rel"])
    name = milestone_branch(milestone)
    kept = parked_branch(name)
    if kept and not git_ok("merge-base", "--is-ancestor", name, "HEAD"):
        fail(f"the branch {name} holds commits that the current branch lacks. Merge or delete it first")
    milestone["path"].unlink()
    progress.regenerate()
    commit(f"Milestone draft removed: {milestone_id}", [progress.PROGRESS] + ([milestone["path"]] if tracked else []))
    if kept:
        # a later draft can get the same id and name, and it must not reopen this branch
        git("branch", "-q", "-D", name)
        print(f"deleted the branch {name} of the parked milestone, its commits are in the current branch")
    print(f"Milestone draft removed: {milestone_id}")


def run(args):
    if args == ["selftest"]:
        from tools.milestone_create_test import selftest

        return selftest()
    require_main()
    if args[:1] == ["draft"] and len(args) == 2:
        draft(args[1])
    elif args[:1] == ["commit"] and len(args) == 2:
        save(args[1])
    elif args[:1] == ["open"] and len(args) <= 2:
        open_draft(args[1] if len(args) == 2 else None)
    elif args[:1] == ["park"] and len(args) == 2:
        park(args[1])
    elif args[:1] == ["order"] and len(args) >= 2:
        order(args[1:])
    elif args == ["renumber"]:
        renumber()
    elif args[:1] == ["remove"] and len(args) == 2:
        remove(args[1])
    else:
        fail("usage: python -m tools.milestone_create <draft <name> | commit <id> | open [<id>] | park <id> | order <id> ... | renumber | remove <id>>")


if __name__ == "__main__":
    main(run)
