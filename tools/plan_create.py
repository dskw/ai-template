import shutil
import tempfile
from pathlib import Path

from tools import check_package, docs_lint, progress
from tools._lib import (
    BUG_ID,
    DOCS_CHECK,
    EXTENSION_HEADER,
    FEATURE_ID,
    PLAN_DIR,
    PLAN_TYPES,
    PLANS,
    PROBLEM_HEADER,
    RESEARCH_CHECK,
    STEP_HEADER,
    Fail,
    active_plans,
    all_steps,
    commit,
    dependency_errors,
    fail,
    git,
    git_ok,
    plan_branch,
    worktree_path,
    read,
    today,
    main,
    open_milestone,
    parse_check,
    plans,
    rel,
    require_branch,
    require_main,
    save_plan,
    table_lines,
    text_errors,
    words,
    write,
    write_table,
)
from tools.milestone_create import section
from tools.provider import TIERS

MODEL_STEP = "Define the data model"

TEMPLATE = """---
id: {id}
milestone: {milestone}
type: {type}
{field}: []
done: []
status: draft
closed:
---
# {id} {title}

## Steps
| Step | Feature | Text | Verification | Dependencies | Tier |
|---|---|---|---|---|---|

## Fix steps
| Step | Feature | Problem | Text | Verification |
|---|---|---|---|---|

## Verification
"""


def skeleton(folder):
    if not (folder / "extensions.md").exists():
        write(folder / "extensions.md", "\n".join(table_lines(EXTENSION_HEADER, [])) + "\n")
    if not (folder / "problems.md").exists():
        table = "\n".join(table_lines(PROBLEM_HEADER, []))
        write(folder / "problems.md", f"## Problems\n{table}\n\n## Records\n")


def drafts():
    return [plan for plan in plans() if plan["meta"]["status"] == "draft" and not plan["archived"]]


def uncommitted(found, in_head):
    """The plans in progress whose plan file no commit holds: a commit of such a plan failed half way."""
    return [plan["id"] for plan in found if plan["meta"]["status"] == "in progress" and not plan["archived"] and not in_head(rel(plan["path"]))]


def restore(path, text, added):
    """Puts a draft back after a refused commit: the text of its plan file, and no file that the commit added."""
    write(path, text)
    for name in added:
        if name.exists():
            name.unlink()


def context():
    milestone = open_milestone()
    if not milestone:
        fail("no open milestone, run milestone-create")
    require_main()
    require_branch()
    return milestone


def start(kind, name):
    if kind not in PLAN_TYPES:
        fail("the type must be feature, fix or refactor")
    if not PLAN_DIR.match(f"M000-P000-{name}"):
        fail("the name must have lower case letters, digits and hyphens")
    milestone = context()
    if drafts():
        fail(f"a draft plan exists: {drafts()[0]['rel']}")
    lost = uncommitted(plans(), lambda name: git_ok("cat-file", "-e", f"HEAD:{name}"))
    if lost:
        fail(f"a plan is in progress without a commit, set it back to draft and run the commit again: {', '.join(lost)}")
    numbers = [int(plan["id"][6:]) for plan in plans() if plan["meta"]["milestone"] == milestone["id"]]
    plan_id = f"{milestone['id']}-P{max(numbers, default=0) + 1:03d}"
    folder = PLANS / f"{plan_id}-{name}"
    field = "bugs" if kind == "fix" else "features"
    title = name.replace("-", " ").capitalize()
    write(folder / "plan.md", TEMPLATE.format(id=plan_id, milestone=milestone["id"], type=kind, field=field, title=title))
    skeleton(folder)
    print(f"draft: {rel(folder)}/plan.md")


def validate(plan, milestone, running=False):
    """The lint errors of a plan. A `running` plan has fix steps, and the bugs that it fixed left the Bugs table."""
    errors = []
    name = f"{plan['rel']}/plan.md"
    if plan["meta"]["milestone"] != milestone["id"]:
        errors.append(f"{name}: the plan must belong to the open milestone {milestone['id']}")
    if not plan["ids"]:
        errors.append(f"{name}: the field '{plan['field']}' is empty")
    if plan["field"] == "features":
        # a refactor plan holds refactor features only; a feature plan holds any feature, its refactor steps first
        refactor = plan["meta"]["type"] == "refactor"
        valid = {
            row["ID"]
            for row in milestone["features"]
            if row["State"] in ("open", "in progress") and (row["Type"] == "refactor" or not refactor)
        }
        pattern = FEATURE_ID
        label = "an open or in progress feature of the type refactor" if refactor else "an open or in progress feature"
    else:
        valid = {row["ID"] for row in milestone["bugs"]} | (set(plan["meta"]["done"]) if running else set())
        pattern, label = BUG_ID, "a bug of the Bugs table"
    for item in plan["ids"]:
        if not pattern.match(item) or item not in valid:
            errors.append(f"{name}: {item} is not {label} of {milestone['id']}")
    for other in active_plans():
        held = [item for item in plan["ids"] if other["field"] == plan["field"] and item in other["ids"]]
        if other["id"] != plan["id"] and held:
            errors.append(f"{name}: the active plan {other['id']} holds {' '.join(held)}")
    if not plan["steps"]:
        errors.append(f"{name}: the Steps table is empty")
    if plan["fixes"] and not running:
        errors.append(f"{name}: the Fix steps table must be empty")
    for step in all_steps(plan):
        errors += [f"{name}: {step['Step']}: {error}" for error in text_errors(step["Text"], "step")]
    acceptance = {row["ID"]: row["Acceptance"] for row in milestone["bugs"]}
    for number, step in enumerate(plan["steps"], 1):
        if step["Step"] != f"S{number:02d}":
            errors.append(f"{name}: step row {number} must have the id S{number:02d}")
        if step["Feature"] not in plan["ids"]:
            errors.append(f"{name}: {step['Step']}: {step['Feature']} is not in the field '{plan['field']}'")
        if not parse_check(step["Verification"]):
            errors.append(f"{name}: {step['Step']}: the verification must be 'TEST <name> passes', 'COMMAND <name> passes' or 'MANUAL <name>'")
        elif plan["field"] == "bugs" and (step["Feature"] in acceptance or not running) and step["Verification"] not in (acceptance.get(step["Feature"]), RESEARCH_CHECK):
            errors.append(f"{name}: {step['Step']}: the verification must be the acceptance of {step['Feature']}, or the research check of a diagnosis")
        errors += dependency_errors(step["Dependencies"], f"{name}: {step['Step']}")
        if step["Tier"] not in ("", *TIERS):
            errors.append(f"{name}: {step['Step']}: the tier must be empty or one of {', '.join(TIERS)}")
    errors += model_errors(plan, name)
    if plan["field"] == "features":
        refactors = {row["ID"] for row in milestone["features"] if row["Type"] == "refactor"}
        other = next((step["Step"] for step in plan["steps"] if step["Feature"] not in refactors), None)
        for step in plan["steps"]:
            if other and step["Feature"] in refactors and step["Step"] > other:
                errors.append(f"{name}: {step['Step']}: the refactor step stands after the step {other} of a feature that is no refactor")
        # the steps of one feature extend the one test of that feature
        for item in plan["ids"]:
            tests = {
                check[1]
                for step in plan["steps"]
                if step["Feature"] == item and (check := parse_check(step["Verification"])) and check[0] == "TEST"
            }
            if len(tests) > 1:
                errors.append(f"{name}: {item} has the tests {', '.join(sorted(tests))}; its steps share one test")
    # a fix plan can start with the research step of a diagnosis; each bug still has one fix step
    for item in plan["ids"]:
        count = sum(step["Feature"] == item and (plan["field"] != "bugs" or step["Verification"] != RESEARCH_CHECK) for step in plan["steps"])
        if count == 0 or (plan["field"] == "bugs" and count != 1):
            errors.append(f"{name}: {item} needs {'one step' if plan['field'] == 'bugs' else 'a step'}")
    checks = [line[2:] for line in (section(plan["text"], "Verification") or "").split("\n") if line.startswith("- ")]
    if not checks or not all(parse_check(check) for check in checks):
        errors.append(f"{name}: the Verification section must list one check per line")
    checks.extend(step["Verification"] for step in all_steps(plan))
    checks.extend(row["Acceptance"] for row in milestone[plan["field"]] if row["ID"] in plan["ids"])
    errors += check_package.manual_errors(checks)
    return errors


def model_errors(plan, name):
    """A plan of a tool with several outputs names them in the field `outputs`. Its first step that is no research
    step defines the data model of these outputs."""
    outputs = plan["meta"].get("outputs", [])
    if not isinstance(outputs, list) or not all(words(item) == 1 for item in outputs):
        return [f"{name}: the field 'outputs' must be a list of names of one word each"]
    first = next((step for step in plan["steps"] if step["Verification"] != RESEARCH_CHECK), None)
    if len(outputs) < 2 or not first or first["Text"].startswith(MODEL_STEP):
        return []
    return [f"{name}: {first['Step']}: the plan names {len(outputs)} outputs, so its first step must start with '{MODEL_STEP}'"]


def default_tier(step, milestone):
    """The tier of the implementor of a step without a tier: `standard` for a refactor step and a docs step."""
    refactors = {row["ID"] for row in milestone["features"] if row["Type"] == "refactor"}
    return "standard" if step["Feature"] in refactors or step["Verification"] == DOCS_CHECK else "deep"


def reviewed():
    """Records a document review round of the draft, so the review yield counts it."""
    found = drafts()
    if len(found) != 1:
        fail("one draft plan is expected")
    skeleton(found[0]["dir"])
    path = found[0]["dir"] / "problems.md"
    write(path, read(path).rstrip("\n") + f"\n- document reviewed {today()}\n")
    print("document review recorded")


def create():
    found = drafts()
    if len(found) != 1:
        fail("one draft plan folder is necessary, run python -m tools.plan_create start <feature|fix> <name>")
    plan = found[0]
    milestone = context()
    errors = validate(plan, milestone) + docs_lint.lint([rel(plan["path"])])[0]
    if errors:
        fail("\n".join(errors))
    before = read(plan["path"])
    added = [plan["dir"] / name for name in ("extensions.md", "problems.md", "progress.md") if not (plan["dir"] / name).exists()]
    skeleton(plan["dir"])
    for step in plan["steps"]:
        step["Tier"] = step["Tier"] or default_tier(step, milestone)
    plan["text"] = write_table(plan["text"], "Steps", STEP_HEADER, plan["steps"], plan["rel"])
    plan["progress"] = [
        {"Step": step["Step"], "Feature": step["Feature"], "State": "open", "Evidence": "", "Round": ""}
        for step in plan["steps"]
    ]
    plan["meta"]["status"] = "in progress"
    save_plan(plan)
    progress.regenerate()
    try:
        commit(f"Plan created: {plan['id']}")
    except Fail as error:
        restore(plan["path"], before, added)
        progress.regenerate()
        git("reset", "-q")
        fail(f"the commit failed, and the plan is a draft again:\n{error}")
    print(f"Plan created: {plan['id']}")
    worktree(plan["id"])


def worktree(plan_id):
    """Creates the branch and the worktree of a plan from the milestone branch, when they do not exist yet."""
    name, path = plan_branch(plan_id), worktree_path(plan_id)
    if not git_ok("rev-parse", "--verify", "--quiet", f"refs/heads/{name}"):
        git("branch", name)
    if not path.exists():
        git("worktree", "add", str(path), name)
    print(f"worktree: {path}")


def sample(texts, outputs, tier=""):
    milestone = {
        "id": "M999",
        "features": [
            {"ID": "F97", "Type": "new", "State": "open", "Acceptance": "TEST tool_outputs passes"},
            {"ID": "F98", "Type": "refactor", "State": "open", "Acceptance": "TEST tool_outputs passes"},
        ],
        "bugs": [],
    }
    steps = [
        {"Step": f"S{number:02d}", "Feature": "F97", "Text": text, "Verification": "TEST tool_outputs passes", "Dependencies": "none", "Tier": tier}
        for number, text in enumerate(texts, 1)
    ]
    meta = {"milestone": "M999", "type": "feature", "outputs": outputs}
    plan = {"id": "M999-P001", "rel": "sample", "meta": meta, "field": "features", "ids": ["F97"], "steps": steps, "fixes": []}
    plan["text"] = "## Verification\n- TEST tool_outputs passes\n"
    return plan, milestone


def selftest():
    errors = []
    model = f"{MODEL_STEP} of the three outputs in the project bindings"
    rows = ("Add the rows of the second output", "Add the rows of the third output")
    for title, texts, outputs, wanted in (
        ("three outputs with the data model step first", (model, *rows), ["alpha", "beta", "gamma"], None),
        ("three outputs without the data model step", ("Add the first output", *rows), ["alpha", "beta", "gamma"], MODEL_STEP),
        ("three outputs with the data model step last", (*rows, model), ["alpha", "beta", "gamma"], MODEL_STEP),
        ("one output without the data model step", ("Add the first output",), ["alpha"], None),
        ("a long step sentence", (docs_lint.sample_text(26),), [], "sentence"),
        ("no outputs field", ("Add the first output",), [], None),
        ("an output of two words", (model,), ["alpha beta", "gamma"], "one word"),
    ):
        try:
            found = validate(*sample(texts, outputs))
        except Fail as error:
            found = [str(error)]
        if (wanted is None and found) or (wanted and not any(wanted in error for error in found)):
            errors.append(f"the plan check of {title}: {found}")
    milestone = sample((), [])[1]
    for title, step, wanted in (
        ("a step of a new feature", {"Feature": "F97", "Verification": "TEST tool_outputs passes"}, "deep"),
        ("a refactor step", {"Feature": "F98", "Verification": "TEST tool_outputs passes"}, "standard"),
        ("a docs step", {"Feature": "F97", "Verification": DOCS_CHECK}, "standard"),
        ("a research step", {"Feature": "F97", "Verification": RESEARCH_CHECK}, "deep"),
    ):
        if default_tier(step, milestone) != wanted:
            errors.append(f"the tier of {title}: {default_tier(step, milestone)}, expected {wanted}")
    found = validate(*sample(("Add the first output",), [], "huge"))
    if not any("tier" in error for error in found):
        errors.append(f"the plan check of an unknown tier: {found}")
    folder = Path(tempfile.mkdtemp())
    try:
        draft, extra = folder / "plan.md", folder / "progress.md"
        draft.write_text("in progress", encoding="utf-8")
        extra.write_text("rows", encoding="utf-8")
        restore(draft, "draft", [extra])
        if draft.read_text(encoding="utf-8") != "draft" or extra.exists():
            errors.append("a refused commit leaves the draft as it was")
    finally:
        shutil.rmtree(folder)
    found = [{"id": "M999-P001", "path": PLANS / "a" / "plan.md", "archived": False, "meta": {"status": "in progress"}}]
    if uncommitted(found, lambda name: False) != ["M999-P001"] or uncommitted(found, lambda name: True):
        errors.append("a plan in progress without a commit is found")
    long_text = "The step " + "adds one more word to this sentence and " * 5 + "ends here"
    case = PLANS / "selftest-plan.md"
    try:
        write(case, f"# Case\n\n{long_text}.\n")
        if not docs_lint.lint([rel(case)])[0]:
            errors.append("a plan file with a sentence over the limit fails the lint")
    finally:
        case.unlink(missing_ok=True)
    if errors:
        fail("plan_create selftest failed:\n" + "\n".join(errors))
    print("plan_create selftest passed: 15 checks")


def run(args):
    if args == ["selftest"]:
        return selftest()
    if args[:1] == ["start"] and len(args) == 3:
        start(args[1], args[2])
    elif args[:1] == ["worktree"] and len(args) == 2:
        require_main()
        if args[1] not in [plan["id"] for plan in active_plans()]:
            fail(f"{args[1]} is no active plan")
        worktree(args[1])
    elif args == ["reviewed"]:
        reviewed()
    elif args == ["commit"]:
        create()
    else:
        fail("usage: python -m tools.plan_create <start <feature|fix|refactor> <name> | reviewed | commit | worktree <plan> | selftest>")


if __name__ == "__main__":
    main(run)
