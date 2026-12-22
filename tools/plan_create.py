import re
import shutil
import tempfile
from pathlib import Path

from tools import check_package, docs_lint, progress, security, wiki_write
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
    read_table,
    rel,
    require_branch,
    require_main,
    save_plan,
    table_lines,
    text_errors,
    WIKI_FOLDER,
    WIKI_PLACE,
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
security:
security_reason:
{field}: []
done: []
status: draft
closed:
---
# {id} {title}

## Steps
| Step | Feature | Text | Verification | Dependencies | Tier | Implements |
|---|---|---|---|---|---|---|

## Fix steps
| Step | Feature | Problem | Text | Verification |
|---|---|---|---|---|

## Verification
"""


IMPLEMENTATION = "implementation.md"
# the tables of the implementation file: heading, header, id prefix, whether a plan with source needs it
IMPLEMENTATION_TABLES = [
    ("Changes", ["ID", "Module or file", "Change"], "I", False),
    ("Boundaries", ["ID", "Module", "Owns", "May call"], "B", True),
    ("Messages", ["ID", "From", "To", "Message or event", "When"], "M", True),
    ("Later changes", ["ID", "A developer must be able to change", "Where"], "L", True),
]


def implementation_text(rows):
    """The text of an implementation file; `rows` holds the rows of a table by its heading."""
    return "# Implementation\n\n" + "\n".join(
        f"## {heading}\n" + "\n".join(table_lines(header, rows.get(heading, []))) + "\n" for heading, header, _, _ in IMPLEMENTATION_TABLES
    )


IMPLEMENTATION_TEXT = implementation_text({})


def load_implementation(folder):
    """The tables of the implementation file by heading, or None when the plan has no such file."""
    path = folder / IMPLEMENTATION
    if not path.exists():
        return None
    text, tables = read(path), {}
    for heading, header, _, required in IMPLEMENTATION_TABLES:
        try:
            tables[heading] = read_table(text, heading, header, rel(path))
        except Fail:
            if not required or heading == "Changes":
                raise
            tables[heading] = None
    return tables


def implementation_errors(plan, name, running):
    """The errors of the implementation file and of the ids that the steps name. A plan from before the file keeps
    working: only a plan that is not running yet needs the file."""
    path = f"{plan['rel']}/{IMPLEMENTATION}"
    try:
        tables = load_implementation(plan["dir"])
    except Fail as error:
        return [str(error)]
    if tables is None:
        return [] if running else [f"{path}: the file is missing, run python -m tools.plan_create reviewed to write its skeleton"]
    errors, known = [], set()
    # a fix plan or a plan of documents alone needs the Changes table only
    source = plan["meta"]["type"] != "fix" and any(step["Verification"] != DOCS_CHECK for step in plan["steps"])
    for heading, _, prefix, required in IMPLEMENTATION_TABLES:
        rows = tables[heading]
        if rows is None:
            if source:
                errors.append(f"{path}: the table '{heading}' is missing")
            continue
        if not rows and (heading == "Changes" or source and heading != "Messages"):
            errors.append(f"{path}: the table '{heading}' is empty")
        for row in rows:
            if not re.fullmatch(prefix + r"\d{2,}", row["ID"]) or row["ID"] in known:
                errors.append(f"{path}: '{row['ID']}' must be a new id of the form {prefix}01")
            known.add(row["ID"])
            if not all(row.values()):
                errors.append(f"{path}: the row {row['ID']} has an empty cell")
            if any(WIKI_FOLDER in cell for cell in row.values()):
                errors.append(f"{path}: the row {row['ID']} names {WIKI_FOLDER}: {WIKI_PLACE}")
    used = set()
    for step in plan["steps"]:
        named = step["Implements"].split()
        if not named and not running and step["Verification"] != RESEARCH_CHECK:
            errors.append(f"{name}: {step['Step']}: the Implements cell must name ids of {IMPLEMENTATION}")
        errors += [f"{name}: {step['Step']}: {item} is no id of {IMPLEMENTATION}" for item in named if item not in known]
        used.update(named)
    errors += [f"{path}: {row['ID']} is named by no step" for row in tables["Changes"] if row["ID"] not in used]
    return errors


def skeleton(folder):
    if not (folder / IMPLEMENTATION).exists():
        write(folder / IMPLEMENTATION, IMPLEMENTATION_TEXT)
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
    wiki_write.require_closed()
    return milestone


def start(plan_type, name):
    if plan_type not in PLAN_TYPES:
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
    field = "bugs" if plan_type == "fix" else "features"
    title = name.replace("-", " ").capitalize()
    write(folder / "plan.md", TEMPLATE.format(id=plan_id, milestone=milestone["id"], type=plan_type, field=field, title=title))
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
        if WIKI_FOLDER in step["Text"]:
            errors.append(f"{name}: {step['Step']}: the step text names {WIKI_FOLDER}: {WIKI_PLACE}")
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
    errors += security.plan_errors(plan["meta"], name, security.project_binding(), running)
    errors += implementation_errors(plan, name, running)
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
    added = [plan["dir"] / name for name in (IMPLEMENTATION, "extensions.md", "problems.md", "progress.md") if not (plan["dir"] / name).exists()]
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


SAMPLE = PLANS / "selftest-impl"
SAMPLE_ROWS = {
    "Changes": [{"ID": "I01", "Module or file": "tools/outputs.py", "Change": "Add the output"}],
    "Boundaries": [{"ID": "B01", "Module": "outputs", "Owns": "the rows", "May call": "none"}],
    "Later changes": [{"ID": "L01", "A developer must be able to change": "the output list", "Where": "outputs.py"}],
}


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
        {"Step": f"S{number:02d}", "Feature": "F97", "Text": text, "Verification": "TEST tool_outputs passes", "Dependencies": "none", "Tier": tier, "Implements": "I01"}
        for number, text in enumerate(texts, 1)
    ]
    meta = {"milestone": "M999", "type": "feature", "outputs": outputs}
    plan = {"id": "M999-P001", "rel": rel(SAMPLE), "dir": SAMPLE, "meta": meta, "field": "features", "ids": ["F97"], "steps": steps, "fixes": []}
    plan["text"] = "## Verification\n- TEST tool_outputs passes\n"
    return plan, milestone


def selftest():
    SAMPLE.mkdir(exist_ok=True)
    try:
        write(SAMPLE / IMPLEMENTATION, implementation_text(SAMPLE_ROWS))
        errors = implementation_cases() + base_cases()
    finally:
        shutil.rmtree(SAMPLE, ignore_errors=True)
    if errors:
        fail("plan_create selftest failed:\n" + "\n".join(errors))
    print("plan_create selftest passed: 26 checks")


def implementation_cases():
    errors = []
    text = lambda rows: implementation_text({**SAMPLE_ROWS, **rows})
    changes = SAMPLE_ROWS["Changes"] + [{"ID": "I02", "Module or file": "tools/more.py", "Change": "Add more"}]
    for title, content, implements, running, plan_type, wanted in (
        ("a valid file", None, "I01", False, "feature", None),
        ("an unknown id in a step", None, "I01 I09", False, "feature", "I09 is no id"),
        ("an id that no step names", text({"Changes": changes}), "I01", False, "feature", "I02 is named by no step"),
        ("a step without an id", None, "", False, "feature", "must name ids"),
        ("a missing file on a new plan", False, "I01", False, "feature", "file is missing"),
        ("a plan from before the file", False, "", True, "feature", None),
        ("a fix plan with the Changes table only", "# Implementation\n\n## Changes\n" + "\n".join(table_lines(IMPLEMENTATION_TABLES[0][1], SAMPLE_ROWS["Changes"])) + "\n", "I01", False, "fix", None),
        ("a feature plan with an empty Boundaries table", text({"Boundaries": []}), "I01", False, "feature", "'Boundaries' is empty"),
        ("a feature plan with an empty Messages table", text({"Messages": []}), "I01", False, "feature", None),
        ("a fix plan with an empty Later changes table", text({"Later changes": []}), "I01", False, "fix", None),
        ("a wiki page in the Changes table", text({"Changes": [{"ID": "I01", "Module or file": "docs/wiki/systems/outputs.md", "Change": "Describe the outputs"}]}), "I01", False, "feature", "I01 names docs/wiki"),
        ("a wiki page in the Later changes table", text({"Later changes": [{"ID": "L01", "A developer must be able to change": "the page", "Where": "docs/wiki/README.md"}]}), "I01", True, "feature", "L01 names docs/wiki"),
        ("a feature plan without the Boundaries table", "# Implementation\n\n## Changes\n" + "\n".join(table_lines(IMPLEMENTATION_TABLES[0][1], SAMPLE_ROWS["Changes"])) + "\n", "I01", False, "feature", "'Boundaries' is missing"),
    ):
        plan, _ = sample(("Add the first output",), [])
        plan["meta"]["type"] = plan_type
        plan["steps"][0]["Implements"] = implements
        target = SAMPLE / IMPLEMENTATION
        if content is False:
            target.unlink()
        elif content:
            write(target, content)
        found = implementation_errors(plan, "sample/plan.md", running)
        write(target, implementation_text(SAMPLE_ROWS))
        if (wanted is None and found) or (wanted and not any(wanted in error for error in found)):
            errors.append(f"the implementation check of {title}: {found}")
    return errors


def base_cases():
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
        ("a step text that names a wiki page", ("Describe the outputs in docs/wiki/systems/outputs.md",), [], "step text names docs/wiki"),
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
    return errors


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
