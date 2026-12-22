"""Keeps the research files: starts a file with the next id, checks its common frame and commits it. A spike of a
research gets its own branch and worktree, which the end of the spike deletes."""

import re
import shutil

from tools._lib import (
    DOCS,
    RESEARCH_ID,
    Fail,
    Problems,
    active_plan,
    commit,
    fail,
    git,
    git_ok,
    in_worktree,
    main,
    main_root,
    milestones,
    open_milestone,
    read,
    rel,
    require_plan,
    run as shell,
    today,
    wiki_reference_errors,
    write,
)

RESEARCH = DOCS / "research"
RESEARCH_FILE = re.compile(rf"^({RESEARCH_ID})-([a-z0-9]+(?:-[a-z0-9]+)*)\.md$")
TITLE = re.compile(rf"^# ({RESEARCH_ID}):? \S")
NAME = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
SOURCES = "## Sources"


def files():
    found = sorted(path for path in RESEARCH.glob("*.md") if RESEARCH_FILE.match(path.name)) if RESEARCH.is_dir() else []
    return {RESEARCH_FILE.match(path.name).group(1): path for path in found}


def id_prefix():
    """The milestone and plan part of a new id: the plan of this worktree, else the open milestone, else the first
    draft milestone."""
    plan = active_plan() if in_worktree() else None
    if plan:
        return plan["id"]
    milestone = open_milestone()
    if milestone:
        return milestone["id"]
    drafts = [item["id"] for item in milestones() if item["meta"]["status"] == "draft" and not item["archived"]]
    if not drafts:
        fail("no open or draft milestone names the research id, run milestone-create")
    return drafts[0]


def research_id(prefix, names):
    """The next id with the prefix: the highest running number of the prefix in `names` plus one. `names` holds the
    names of the research files of each branch and of the work tree."""
    numbers = [int(match.group(1)) for name in names if (match := re.match(rf"^{re.escape(prefix)}-R(\d{{2}})-", name))]
    number = max(numbers, default=0) + 1
    if number > 99:
        fail(f"{prefix} has 99 research files")
    return f"{prefix}-R{number:02d}"


def next_id():
    # an id is never used twice, so the git history of each branch counts too
    history = git("log", "--all", "--name-only", "--format=", "--", rel(RESEARCH), check=False)
    names = [line.rsplit("/", 1)[-1] for line in history.splitlines() if line.strip()]
    names += [path.name for path in files().values()]
    return research_id(id_prefix(), names)


def start(name):
    if not NAME.match(name):
        fail("the name must have lower case letters, digits and hyphens")
    item = next_id()
    path = RESEARCH / f"{item}-{name}.md"
    title = name.replace("-", " ")
    write(path, f"# {item}: {title[:1].upper() + title[1:]}\n\nDate: {today()}. Scope:\n\n{SOURCES}\n")
    print(f"research file: {rel(path)}")


def frame_errors(path):
    """The errors of the common frame of a research file: the title with the id, the line with date and scope, and
    the section of the sources. Each part between them has the shape that fits the subject."""
    name = rel(path)
    lines = [line.rstrip() for line in read(path).split("\n")]
    filled = [line for line in lines if line]
    errors = []
    title = TITLE.match(filled[0]) if filled else None
    if not title or title.group(1) != RESEARCH_FILE.match(path.name).group(1):
        errors.append(f"{name}: the first line must be the title with the id of the file")
    scope = filled[1] if len(filled) > 1 else ""
    if not scope.startswith("Date") or not re.search(r"\d{4}-\d{2}-\d{2}", scope) or len(scope.split()) < 5:
        errors.append(f"{name}: the line under the title must hold the date and the scope")
    if SOURCES not in lines:
        errors.append(f"{name}: the section {SOURCES} is missing")
    else:
        body = lines[lines.index(SOURCES) + 1 :]
        end = next((index for index, line in enumerate(body) if line.startswith("## ")), len(body))
        if not any(body[:end]):
            errors.append(f"{name}: the section {SOURCES} is empty")
    return errors + wiki_reference_errors(name, "\n".join(lines))


def find(item):
    known = files()
    if item not in known:
        fail(f"no research file {item}")
    return known[item]


def check(items):
    paths = [find(item) for item in items] if items else list(files().values())
    errors = [error for path in paths for error in frame_errors(path)]
    if errors:
        fail("\n".join(errors))
    print(f"research ok: {len(paths)} files")


def save(item):
    path = find(item)
    errors = frame_errors(path)
    if errors:
        fail("\n".join(errors))
    commit(f"Research added: {item}", [path])
    if "-P" not in item:
        scratch = RESEARCH / "tmp" / item
        if scratch.exists():
            if scratch.resolve() != DOCS.parent.resolve() / "docs" / "research" / "tmp" / item:
                fail(f"refusing linked research folder {scratch}")
            shutil.rmtree(scratch)
    print(f"committed {rel(path)}")


def finish(step_id):
    """Commits the research files of a research step and answers each open problem of the step with that commit."""
    from tools import step_close
    from tools.approve import step_base

    plan = require_plan()
    base = step_base(Problems(plan), step_id)
    changed = set(git("diff", "--name-only", base, "--", rel(RESEARCH)).splitlines())
    changed |= set(git("ls-files", "-o", "--exclude-standard", "--", rel(RESEARCH)).splitlines())
    paths = [path for path in files().values() if rel(path) in changed]
    if not paths:
        fail(f"the step {step_id} changed no research file")
    errors = [error for path in paths for error in frame_errors(path)]
    if errors:
        fail("\n".join(errors))
    ids = " ".join(RESEARCH_FILE.match(path.name).group(1) for path in paths)
    if not commit(f"Research added: {ids}", paths):
        fail(f"the research files {ids} have no change since their last commit: answer each problem with python -m tools.step_close answer-problem")
    print(f"committed {' '.join(rel(path) for path in paths)}")
    step_close.answer_open(step_id, "HEAD")


def spike_place(item):
    if not re.fullmatch(RESEARCH_ID, item):
        fail(f"{item} is no research id")
    return f"spike/{item}", main_root() / ".worktrees" / f"spike-{item}"


def spike(item):
    """Creates the branch and the worktree of a spike from HEAD. No commit of the spike reaches the milestone branch."""
    find(item)
    name, path = spike_place(item)
    if not git_ok("rev-parse", "--verify", "--quiet", f"refs/heads/{name}"):
        git("branch", name, "HEAD")
    if not path.exists():
        git("worktree", "add", str(path), name)
    print(f"spike worktree: {path}")


def spike_end(item):
    """Deletes the worktree and the branch of a spike."""
    name, path = spike_place(item)
    if path.exists():
        code, output = shell(["git", "worktree", "remove", "--force", str(path)])
        if code != 0:
            fail(f"the spike worktree {path} is in use, close the programs there:\n{output}")
    shell(["git", "worktree", "prune"])
    if git_ok("rev-parse", "--verify", "--quiet", f"refs/heads/{name}"):
        git("branch", "-D", name)
    print(f"spike {item} removed")


def selftest():
    """Checks the id forms on sample names: two plans get two ids, each with its plan, and both forms pass."""
    errors = []
    names = ["R051-bug-causes.md", "M012-P021-R01-swarm-paths.md", "M012-P022-R03-hole-edges.md", "M012-R02-light-cost.md"]
    first, second = research_id("M012-P021", names), research_id("M012-P022", names)
    if (first, second) != ("M012-P021-R02", "M012-P022-R04"):
        errors.append(f"two plans at the same time: {first} and {second}")
    for prefix, wanted in (("M012", "M012-R03"), ("M013-P001", "M013-P001-R01"), ("M013", "M013-R01")):
        found = research_id(prefix, names)
        if found != wanted:
            errors.append(f"the next id of {prefix}: {found}, not {wanted}")
    for name in names:
        if not RESEARCH_FILE.match(name):
            errors.append(f"the file name {name} does not pass")
    for name in ("M012-P021-R1-swarm.md", "R51-bug.md", "M012-P21-R01-swarm.md", "P021-R01-swarm.md"):
        if RESEARCH_FILE.match(name):
            errors.append(f"the file name {name} passes")
    for title, item in (("# M012-P021-R01: Swarm paths", "M012-P021-R01"), ("# M012-R02 Light cost", "M012-R02"), ("# R051: Bug causes", "R051")):
        match = TITLE.match(title)
        if not match or match.group(1) != item:
            errors.append(f"the title '{title}' does not name {item}")
    if spike_place("M012-P021-R01")[0] != "spike/M012-P021-R01":
        errors.append("the spike branch of a new id")
    try:
        spike_place("M012-P021")
        errors.append("the spike of a plan id passes")
    except Fail:
        pass
    if errors:
        fail("research selftest failed:\n" + "\n".join(errors))
    print("research selftest passed: 17 checks")


def run(args):
    if args == ["selftest"]:
        selftest()
    elif len(args) == 2 and args[0] == "start":
        start(args[1])
    elif len(args) == 2 and args[0] == "spike":
        spike(args[1])
    elif len(args) == 2 and args[0] == "spike-end":
        spike_end(args[1])
    elif args[:1] == ["check"]:
        check(args[1:])
    elif len(args) == 2 and args[0] == "commit":
        save(args[1])
    elif len(args) == 2 and args[0] == "finish":
        finish(args[1])
    else:
        fail("usage: python -m tools.research start <name> | check [<id> ...] | commit <id> | finish <step> | spike <id> | spike-end <id> | selftest")


if __name__ == "__main__":
    main(run)
