import os
import re
import subprocess
import sys
import time
import tomllib

from tools import wiki_write
from tools._lib import (
    DRAFT_ONLY,
    GENERATED,
    PARK_BRANCH,
    PROJECT_FILE,
    ROOT,
    SHARED,
    TOOL_OWNED,
    Fail,
    any_match,
    DESIGN_SUBJECT,
    common_dir,
    git,
    hook_input,
    in_worktree,
    lifted_files,
    main,
    main_root,
    merging,
    outside,
    read,
    read_meta,
    setup_root,
    split_hook,
)

GENERATED_MESSAGE = "Generated file. Edit the source and run the generator."
OUTSIDE_MESSAGE = "Outside the repository. An agent writes only inside the repository, a temporary file into its tmp folders."
TOOL_MESSAGE = "Write protected. Every write to this file goes through a tool, see docs/rulesets/ACCESS_RULES.md."
ORCHESTRATOR_MESSAGE = "The main session cannot write source or test files here. Follow the delegation rules in docs/rulesets/SETUP_RULES.md (D2552 and D2557)."
# a provider whose hook input names no agent, or that runs no lead team: its main session keeps its writes
NO_TEAM_HOOKS = ("antigravity", "pi")
# the first write of an agent binds it to the root of that write; a binding older than this many seconds goes away
BINDING_AGE = 7 * 24 * 3600
DESIGN = "docs/design/"
DESIGN_WRITE = ("approval", "agent")
DESIGN_MESSAGE = (
    "The design folder takes a write of the agent only after an approval. Show the user the proposed design text. After the user "
    'approves the write, the main session runs python -m tools.approve "<file or folder under docs/design/>" edit --answer "<reason of the user>" alone.'
)


def outside_allowed(name):
    roots = [os.path.join(os.path.expanduser("~"), ".claude")]
    path = os.path.normcase(os.path.abspath(name))
    return any(path.startswith(os.path.normcase(os.path.abspath(root)) + os.sep) for root in roots)


def block_reason(name, access, lifted=(), reviewer=False):
    """The refusal of a write, or None. `lifted` holds the files of an approved edit: they take a write until the next
    commit."""
    if outside(name):
        return None if outside_allowed(name) else OUTSIDE_MESSAGE
    if any_match(name, GENERATED):
        return GENERATED_MESSAGE
    if any_match(name, SHARED) and in_worktree():
        if (reviewer and access == "write" and name.startswith("docs/milestones/tmp/")
                and (ROOT / name).resolve().is_relative_to(ROOT / "docs/milestones/tmp")
                and not git("branch", "--show-current").startswith(("plan/", f"{PARK_BRANCH}/"))):
            return None
        return f"Shared file of the milestone. Write it in the main repository: {main_root()}"
    if name in lifted and access == "write":
        return None
    if any_match(name, TOOL_OWNED):
        return TOOL_MESSAGE
    if any_match(name, DRAFT_ONLY):
        if access != "write":
            return "Write protected. A milestone file, a plan file or an implementation file is not deleted and not renamed."
        # the implementation file has no status of its own: the plan file beside it holds it
        path = (ROOT / name).with_name("plan.md") if name.endswith("/implementation.md") else ROOT / name
        if path.exists():
            try:
                status = read_meta(read(path), name).get("status")
            except Fail:
                status = None
            if status != "draft":
                return TOOL_MESSAGE
    return None


def bound_root(agent, create=True):
    """The root that the agent writes in. The first write of the agent binds it to this root."""
    folder = common_dir() / "setup-agents"
    path = folder / "".join(char if char.isalnum() or char in "-_" else "_" for char in str(agent))
    if not create:
        return path.read_text(encoding="utf-8").strip() if path.exists() else None
    folder.mkdir(exist_ok=True)
    try:
        with open(path, "x", encoding="utf-8") as handle:
            handle.write(str(ROOT.resolve()))
    except FileExistsError:
        return path.read_text(encoding="utf-8").strip()
    for old in folder.iterdir():
        if time.time() - old.stat().st_mtime > BINDING_AGE:
            old.unlink(missing_ok=True)
    return str(ROOT.resolve())


def agent_reason(data):
    agent = data.get("agent_id")
    if not agent:
        return None
    bound = bound_root(agent)
    if bound == str(ROOT.resolve()):
        return None
    return f"The agent writes in {bound}. One agent writes in one worktree: start a new agent for this worktree."


def orchestrator_reason(name, data, project, provider=None, worktree=False):
    """The refusal of a source or test write of the main session that orchestrates lead teams, or None. The session
    of the main repository writes such a file in no checkout, so the path can lie in a worktree. An agent, a session
    that started in a worktree and a project with `teams = "off"` keep their writes."""
    if data.get("agent_id") or data.get("agent_type") or worktree or provider in NO_TEAM_HOOKS or project.get("teams", "on") == "off":
        return None
    roots = tuple(root.removeprefix("./").rstrip("/").lower() + "/" for entry in project.get("language", []) for root in entry["source"] + entry["tests"])
    path = re.sub(r"^\.worktrees/[^/]+/", "", name).lower()
    return ORCHESTRATOR_MESSAGE if roots and path.startswith(roots) else None


def session_reason(name, data):
    # a skill gives the main session the conflicts of an unfinished merge in the main repository
    if data.get("agent_id") or data.get("agent_type") or in_worktree() or not PROJECT_FILE.exists() or merging():
        return None
    try:
        project = tomllib.loads(read(PROJECT_FILE))
    except tomllib.TOMLDecodeError:
        return None
    return orchestrator_reason(name, data, project, os.environ.get("SETUP_PROVIDER") or data.get("provider"))


# a commit of a close ends each design approval below it
DESIGN_END = "^(Step closed|Plan merged|Plan closed|Milestone closed): "


def design_folder(name):
    return name.replace("\\", "/").removeprefix("./").strip("/").lower() + "/"


def design_binding_errors(project):
    found = []
    if project.get("design_write", "approval") not in DESIGN_WRITE:
        found.append("tools/project.toml: design_write must be 'approval' or 'agent'")
    folders = project.get("design_folders", [])
    if not isinstance(folders, list) or not all(isinstance(name, str) and ".." not in name and len(design_folder(name)) > len(DESIGN) and design_folder(name).startswith(DESIGN) for name in folders):
        found.append("tools/project.toml: design_folders must be a list of folders under docs/design/")
    return found


def design_reason(name, project, approved=()):
    """The refusal of a write to the design folder of an initialized project, or None. `approved` holds the files and
    the folders that an approved edit opens."""
    path = name.lower()
    if not path.startswith(DESIGN) or project.get("design_write", "approval") == "agent":
        return None
    folders = project.get("design_folders", [])
    opened = [design_folder(folder) for folder in folders if isinstance(folder, str)] if isinstance(folders, list) else []
    opened += [design_folder(path) for path in approved]
    if any((path + "/").startswith(folder) for folder in opened if folder.startswith(DESIGN) and len(folder) > len(DESIGN)):
        return None
    return DESIGN_MESSAGE


def design_refusal(name):
    """The design refusal of a path of this root or of another worktree. A project whose `HEAD` holds no bindings is
    in `project-init` or `project-takeover`, so each write passes. An approved edit opens its path until the first
    commit that changes the path, or until the close of a step, a plan or a milestone."""
    path = os.path.realpath(os.path.join(ROOT, name))
    root = setup_root(path) or ROOT.resolve()
    try:
        relative = os.path.relpath(path, root).replace("\\", "/")
    except ValueError:
        return None
    if not relative.lower().startswith(DESIGN):
        return None

    def shown(*args):
        result = subprocess.run(["git", "--no-optional-locks", *args], cwd=root, capture_output=True, encoding="utf-8", errors="replace")
        return result.stdout if result.returncode == 0 else None

    bindings = shown("show", "HEAD:tools/project.toml")
    if bindings is None:
        return None
    try:
        project = tomllib.loads(bindings.lstrip("\ufeff"))
    except tomllib.TOMLDecodeError:
        project = {}
    approved = []
    for line in (shown("log", "-i", "--fixed-strings", "--grep", "Approval recorded: " + DESIGN, "--format=%H%x09%s") or "").splitlines():
        revision, _, subject = line.partition("\t")
        match = DESIGN_SUBJECT.fullmatch(subject)
        span = f"{revision}..HEAD"
        closed = shown("log", "-1", "--format=%H", "-E", "--grep", DESIGN_END, span)
        if match and closed == "" and shown("log", "-1", "--format=%H", span, "--", f":(literal,icase){match.group(1)}") == "":
            approved.append(match.group(1))
    return design_reason(relative, project, approved)


def selftest():
    project = {"language": [{"source": ["src"], "tests": ["tests/"]}]}
    agent = {"agent_id": "a1", "agent_type": "lead"}
    cases = [
        ("the main session writes a source file", orchestrator_reason("src/a.ts", {}, project), True),
        ("the main session writes a test file of a worktree", orchestrator_reason(".worktrees/M001-P001/tests/a.ts", {}, project), True),
        ("the main session writes a document", orchestrator_reason("docs/design/a.md", {}, project), False),
        ("a folder with the start of a source root", orchestrator_reason("srcs/a.ts", {}, project), False),
        ("an agent writes a source file", orchestrator_reason("src/a.ts", agent, project), False),
        ("a session of a worktree writes a source file", orchestrator_reason("src/a.ts", {}, project, worktree=True), False),
        ("a project with teams off", orchestrator_reason("src/a.ts", {}, {**project, "teams": "off"}), False),
        ("a provider without agents in its hook input", orchestrator_reason("src/a.ts", {}, project, "antigravity"), False),
        ("a provider with one session", orchestrator_reason("src/a.ts", {}, project, "pi"), False),
        ("a provider with lead teams", orchestrator_reason("src/a.ts", {}, project, "codex"), True),
        ("a project without language bindings", orchestrator_reason("src/a.ts", {}, {}), False),
        ("an agent that the hook input names by its type alone", orchestrator_reason("src/a.ts", {"agent_type": "lead"}, project), False),
        ("another case of a source root", orchestrator_reason("SRC/a.ts", {}, project), True),
        ("a source root with a leading dot", orchestrator_reason("src/a.ts", {}, {"language": [{"source": ["./src"], "tests": []}]}), True),
        ("a design write without a setting", design_reason("docs/design/PROJECT.md", {}), True),
        ("a design write of a project that lets the agent write", design_reason("docs/design/PROJECT.md", {"design_write": "agent"}), False),
        ("a design write in a bound subfolder", design_reason("docs/design/sketches/a.md", {"design_folders": ["docs/design/sketches"]}), False),
        ("a design write beside a bound subfolder", design_reason("docs/design/sketches2/a.md", {"design_folders": ["docs/design/sketches/"]}), True),
        ("a binding that names the whole design folder", design_reason("docs/design/a.md", {"design_folders": ["docs/design"]}), True),
        ("a design write of an approved file", design_reason("docs/design/PROJECT.md", {}, ["docs/design/PROJECT.md"]), False),
        ("a design write beside an approved file", design_reason("docs/design/OTHER.md", {}, ["docs/design/PROJECT.md"]), True),
        ("a design write in an approved folder", design_reason("docs/design/ui/a.md", {}, ["docs/design/PROJECT.md", "docs/design/ui/"]), False),
        ("a design write of an approved file with a space", design_reason("docs/design/route plan.md", {}, ["docs/design/Route plan.md"]), False),
        ("a design write in another case", design_reason("Docs/Design/a.md", {}), True),
        ("a write outside the design folder", design_reason("docs/designs/a.md", {}), False),
        ("an unknown value of design_write", design_binding_errors({"design_write": "yes"}), True),
        ("a design folder outside the design folder", design_binding_errors({"design_folders": ["docs/wiki"]}), True),
        ("the whole design folder as a design folder", design_binding_errors({"design_folders": ["docs/design/"]}), True),
        ("valid design bindings", design_binding_errors({"design_write": "agent", "design_folders": ["docs/design/sketches"]}), False),
        ("a project without design bindings", design_binding_errors({}), False),
    ]
    failed = [title for title, found, wanted in cases if bool(found) != wanted]
    if failed:
        raise Fail("pre_write selftest failed:\n" + "\n".join(failed))
    print(f"pre_write selftest passed: {len(cases)} checks")


def run(args):
    if args == ["selftest"]:
        return selftest()
    data = {} if args else hook_input()
    code, paths = split_hook("pre_write", [], data, args)
    lifted = lifted_files()[1] if any(any_match(name, TOOL_OWNED + DRAFT_ONLY) for name, _ in paths) else []
    reviewer = data.get("agent_type") == "reviewer" and bool(data.get("agent_id"))
    for name, access in paths:
        reason = block_reason(name, access, lifted, reviewer) or (None if outside(name) else wiki_write.refusal(name, "write") or design_refusal(name) or agent_reason(data) or session_reason(name, data))
        if reason:
            print(f"{name}: {reason}", file=sys.stderr)
            code = 2
    return code


if __name__ == "__main__":
    main(run)
