import datetime
import json
import os
import posixpath
import re
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
MILESTONES = DOCS / "milestones"
PLANS = DOCS / "plans"
PROJECT_FILE = ROOT / "tools" / "project.toml"
CHANGELOG = ROOT / "CHANGELOG.md"
# the logs of the tools lie in this folder of the temporary folder of a plan or of the milestones, which git ignores
LOG_FOLDER = "logs"

MILESTONE_FILE = re.compile(r"^(M\d{3})-([a-z0-9]+(?:-[a-z0-9]+)*)\.md$")
PLAN_DIR = re.compile(r"^(M\d{3})-(P\d{3})-([a-z0-9]+(?:-[a-z0-9]+)*)$")
FEATURE_ID = re.compile(r"^F\d{2}$")
BUG_ID = re.compile(r"^B\d{2}$")
STEP_ID = re.compile(r"^S\d{2}(-fix)?$")
PROBLEM_ID = re.compile(r"^N\d{2}$")
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
CHECK = re.compile(r"^(?:(TEST) (\S(?:.*\S)?) passes|(COMMAND) (\S+) passes|(MANUAL) (\S+))$")

FEATURE_HEADER = ["ID", "Feature", "Type", "Acceptance", "Plans", "State"]
BUG_HEADER = ["ID", "Bug", "Feature", "Source", "Acceptance", "Cause", "Evidence"]
# a milestone file from before the Cause or the Evidence column is read too; its next write adds the columns
OLD_BUG_HEADERS = [["ID", "Bug", "Feature", "Source", "Acceptance"], ["ID", "Bug", "Feature", "Source", "Acceptance", "Cause"]]
STEP_HEADER = ["Step", "Feature", "Text", "Verification", "Dependencies", "Tier", "Implements"]
# a plan from before the Dependencies, the Tier or the Implements column keeps its table
OLD_STEP_HEADER = [
    ["Step", "Feature", "Text", "Verification"],
    ["Step", "Feature", "Text", "Verification", "Dependencies"],
    ["Step", "Feature", "Text", "Verification", "Dependencies", "Tier"],
]
FIX_HEADER = ["Step", "Feature", "Problem", "Text", "Verification"]
PROGRESS_HEADER = ["Step", "Feature", "State", "Evidence", "Round"]
PROBLEM_HEADER = ["ID", "Step", "Round", "Severity", "Rule", "Topic", "Location", "Trigger", "Class", "Fix", "Evidence", "Cause", "Answer", "Check"]
# a problems file from before the Cause column is read too; its next write adds the column
EVIDENCE_PROBLEM_HEADER = ["ID", "Step", "Round", "Severity", "Rule", "Topic", "Location", "Trigger", "Class", "Fix", "Evidence", "Answer", "Check"]
# why the agent made an Important problem: the first, the second and the fifth cause lie in the setup
CAUSES = ("missing input", "wrong input", "input ignored", "rule not followed", "tool or procedure", "capability")
# a problems file from before the Topic column keeps its table
OLD_PROBLEM_HEADER = ["ID", "Step", "Round", "Severity", "Rule", "Location", "Trigger", "Class", "Fix", "Answer", "Check"]
# a problems file from before the Evidence column is read too; its next write adds the column
TOPIC_PROBLEM_HEADER = ["ID", "Step", "Round", "Severity", "Rule", "Topic", "Location", "Trigger", "Class", "Fix", "Answer", "Check"]
EXTENSION_HEADER = ["ID", "Extension", "Source", "Decision", "Detail"]
OLD_EXTENSION_HEADER = ["ID", "Extension", "Decision", "Detail"]
MILESTONE_HEADER = ["Milestone", "Features", "Done", "Bugs", "Status"]
DEPENDENCY_HEADER = ["ID", "Systems", "Trigger", "Action", "Validation"]
# a dependencies table from before the Systems column is read too; its next write adds the column
OLD_DEPENDENCY_HEADER = ["ID", "Trigger", "Action", "Validation"]
DEPENDENCY_ID = re.compile(r"^DEP-\d{2}$")
PLAN_TYPES = ("feature", "fix", "refactor")
# a step with this verification is a research step: it adds a research file and changes no source or test file
RESEARCH_CHECK = "COMMAND research_check passes"
# a step with this verification is a docs step
DOCS_CHECK = "COMMAND docs_lint passes"
# the id of a research file names its milestone and plan and a running number, for example M012-P021-R01, or M012-R01
# outside a plan; the ids R001 to R051 of the files before that form stay
RESEARCH_ID = r"R\d{3}|M\d{3}(?:-P\d{3})?-R\d{2}"
# the commands that each project has without a row in its bindings
BUILTIN_COMMANDS = {"research_check": "python -m tools.research check", "docs_lint": "python -m tools.docs_lint"}
FEATURE_TYPES = ("new", "update", "refactor")

# the files that a generator writes; an agent edits the source
GENERATED = [
    ".claude/**",
    ".codex/**",
    ".pi/extensions/setup-hooks.ts",
    ".pi/settings.json",
    ".pi/mcp.json",
    ".agents/.generated/**",
    ".agents/agents/**",
    ".agents/hooks.json",
    ".agents/mcp_config.json",
    "CLAUDE.md",
    ".mcp.json",
    "docs/MEMORY.md",
    "experiments/EXPERIMENTS.md",
    "docs/wiki/assets/pages.js",
]
# the files that only a tool writes and commits
TOOL_OWNED = [
    "docs/milestones/PROGRESS.md",
    "docs/milestones/archive/**",
    "docs/plans/archive/**",
    "docs/plans/*/progress.md",
    "docs/plans/*/problems.md",
    "docs/plans/*/evidence/**",
    "docs/milestones/evidence/**",
    "docs/IDEAS.md",
    "docs/ARCHITECTURE.md",
]
# the tool that writes each file of a tool, for the message of a refused work tree
WRITERS = [
    ("docs/plans/*/problems.md", "the problem commands of python -m tools.step_close, or a state tool"),
    ("docs/plans/*/plan.md", "python -m tools.step_close or python -m tools.plan_close"),
    ("docs/plans/*/progress.md", "python -m tools.step_close"),
    ("docs/plans/*/evidence/**", "python -m tools.test, or python -m tools.step_close add-evidence"),
    ("docs/milestones/evidence/**", "python -m tools.progress add-bug"),
    ("docs/IDEAS.md", "python -m tools.ideas"),
    ("docs/ARCHITECTURE.md", "python -m tools.architecture"),
    ("docs/milestones/**", "python -m tools.progress or a milestone tool"),
    ("docs/MEMORY.md", "python -m tools.memory_index"),
    ("docs/wiki/assets/pages.js", "python -m tools.build_wiki_bundle"),
]
# a milestone file and a plan file are editable while their status is draft, then only a tool writes them
DRAFT_ONLY = ["docs/milestones/M*.md", "docs/plans/*/plan.md", "docs/plans/*/implementation.md"]
# the files of the whole milestone: a session writes them in the main repository, never in the worktree of a plan
SHARED = [
    "docs/milestones/**",
    "docs/IDEAS.md",
    "docs/memories/**",
    "docs/MEMORY.md",
    "docs/ARCHITECTURE.md",
]
# a tool sets this variable for its own commit, so the commit check accepts a tool-owned file
TOOL_COMMIT = "SETUP_TOOL_COMMIT"

RECORD_TYPES = [
    "milestone manual passed",
    "milestone manual failed",
    "plan manual passed",
    "plan manual failed",
    "bug verified withdrawn",
    "step started",
    "review deferred",
    "step reviewed",
    "review restarted",
    "review completed",
    "step reverted",
    "step blocked",
    "step unblocked",
    "manual passed",
    "manual failed",
    "on demand passed",
    "on demand failed",
    "suite passed",
    "suite failed",
    "command passed",
    "command failed",
    "bug verified",
    "plan reviewed",
    "document reviewed",
    "fix added",
    "refactor added",
    "review passed",
    "plan blocked",
    "plan unblocked",
    "tuning done",
    "approved",
    "rejected",
    "text changed",
    "dependencies removed",
    "check added",
    "edit approved",
    "plan stopped",
]
# the record lines of a milestone file, in its optional section Records
MILESTONE_RECORD_TYPES = ["feature dropped", "feature changed", "bug dropped", "milestone reviewed", "security skipped", "security reviewed", "edit approved"]


class Fail(Exception):
    pass


def fail(message):
    raise Fail(message)


def main(function):
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    if not tempfile.tempdir:
        tempfile.tempdir = str(MILESTONES / "tmp")
        os.makedirs(tempfile.tempdir, exist_ok=True)
    try:
        code = function(sys.argv[1:])
    except Fail as error:
        print(error, file=sys.stderr)
        code = 1
    sys.exit(code or 0)


def system_temp():
    """The temporary folder of the system, for a run that must not see the files of the repository."""
    saved, tempfile.tempdir = tempfile.tempdir, None
    try:
        return tempfile.gettempdir()
    finally:
        tempfile.tempdir = saved


def today():
    return datetime.date.today().isoformat()


def rel(path):
    return Path(path).resolve().relative_to(ROOT).as_posix()


def read(path):
    return Path(path).read_text(encoding="utf-8")


def write(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    with open(temp, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    os.replace(temp, path)


def write_bytes(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_bytes(data)
    os.replace(temp, path)


def evidence_source(path):
    """The file that a record of a reproducible bug copies: a file of the repository, and not an evidence file."""
    source = Path(path) if Path(path).is_absolute() else ROOT / path
    if not source.is_file():
        fail(f"the evidence {path} is no file")
    try:
        name = rel(source)
    except ValueError:
        fail(f"the evidence {path} lies outside the repository. Write it into the tmp folder of the plan or of the milestones")
    if "/evidence/" in f"/{name}":
        fail(f"{name} is an evidence file already. Name the log or the file of the reproduction")
    return source


def evidence_data(source):
    """The bytes of a copied evidence file; a text file gets LF line endings for the encoding check."""
    data = source.read_bytes()
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return data
    return data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")


def words(text):
    return len(text.split())


# the most words of a record text: a step, feature or bug text, a problem cell, an answer, an extension row, a finding
RECORD_WORDS = 40
# the least and the most words of each type of text that a tool writes; `python -m tools.docs_lint text` checks them
TEXT_LIMITS = {
    "step": (1, RECORD_WORDS),
    "feature": (1, RECORD_WORDS),
    "bug": (1, RECORD_WORDS),
    "problem-cell": (1, RECORD_WORDS),
    "topic": (1, 2),
    "sentence": (1, 25),
}
SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


def text_errors(text, text_type):
    """Each limit of its type that a text breaks. A text of the type `sentence` can hold several sentences, and each
    of them keeps the limit."""
    low, high = TEXT_LIMITS[text_type]
    errors = []
    count = words(text)
    if text_type != "sentence" and not low <= count <= high:
        errors.append(f"the {text_type} text has {count} words, the limit is {low} to {high}")
    if text_type in ("sentence", "step") and not errors:
        low, high = TEXT_LIMITS["sentence"]
        for part in SENTENCE_END.split(text.strip()):
            count = words(part)
            if not low <= count <= high:
                errors.append(f"the sentence '{part}' has {count} words, the limit is {low} to {high}")
    if "|" in text or "\n" in text.strip() or (text_type == "step" and re.search(r"[\x00-\x08\x0a-\x1f\x7f]", text)):
        errors.append(f"the {text_type} text must be one line without '|'")
    found = "".join(sorted({char for char in text if not char.isascii()}))
    if found:
        errors.append(f"the {text_type} text holds the non-ASCII characters {found!r}")
    return errors


# the answers of Git that hold until a process changes the repository
_GIT = {}
GIT_OPTIONS = ("--no-optional-locks", "--literal-pathspecs", "--no-replace-objects")
GIT_READS = ("rev-parse", "log", "show", "cat-file", "diff", "ls-files", "check-ignore", "merge-base", "status", "--version")


def git_read(command):
    """Whether a command is a Git query that changes no branch and no revision."""
    if isinstance(command, str) or list(command[:1]) != ["git"]:
        return False
    args = [arg for arg in command[1:] if arg not in GIT_OPTIONS]
    return args[:1] in ([name] for name in GIT_READS)


def git_facts():
    """The Git folder, the shared Git folder and the branch from one Git process, or None outside a repository and
    before the first commit. The branch holds until `run` starts a process that can change it."""
    if "dir" not in _GIT:
        result = subprocess.run(["git", "rev-parse", "--git-dir", "--git-common-dir", "--symbolic-full-name", "HEAD"], cwd=ROOT, capture_output=True, encoding="utf-8", errors="replace")
        lines = result.stdout.splitlines()
        if result.returncode != 0 or len(lines) != 3 or not (lines[2] == "HEAD" or lines[2].startswith("refs/heads/")):
            return None
        _GIT.update(dir=lines[0], common=lines[1], branch=lines[2].removeprefix("refs/heads/") if lines[2] != "HEAD" else "")
    return _GIT


def run(command, stdin=None, env=None, cwd=None, timeout=None):
    if not git_read(command):
        _GIT.pop("branch", None)
    result = subprocess.run(
        command,
        cwd=cwd or ROOT,
        shell=isinstance(command, str),
        input=stdin,
        env={**os.environ, **env} if env else None,
        timeout=timeout,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    output = result.stdout.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
    return result.returncode, output


def tool(name, *args, env=None):
    return run([sys.executable, "-m", f"tools.{name}", *args], env=env)


def git(*args, check=True):
    code, output = run(["git", *args])
    if check and code != 0:
        fail(f"git {' '.join(args)} failed:\n{output.strip()}")
    return output.strip()


def git_ok(*args):
    return run(["git", *args])[0] == 0


def head():
    return git("rev-parse", "HEAD")


# the evidence of the test runs of a step; it stays uncommitted until the review start or the close of the step
STEP_EVIDENCE = "docs/plans/*/evidence/*-test.txt"


def clean_tree():
    """Whether the work tree holds no change. The uncommitted evidence of a step does not count."""
    return not [name for name in dirty_files() if not glob_match(name, STEP_EVIDENCE)]


def dirty_files(cwd=None):
    result = subprocess.run(["git", "--no-optional-locks", "status", "--porcelain", "--no-renames", "--untracked-files=all"], cwd=cwd or ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode:
        fail(f"git status failed:\n{result.stderr.strip()}")
    return [line[3:].strip('"') for line in result.stdout.splitlines() if len(line) > 3]


def writer(name):
    """The tool that writes a file, or None for a file that no tool writes."""
    if any_match(name, [pattern for pattern in GENERATED if not pattern.startswith(("docs/", "experiments/"))]):
        return "python -m tools.provider"
    return next((tool_name for pattern, tool_name in WRITERS if glob_match(name, pattern)), None)


def unclean(place="the work tree", cwd=None):
    """The message for a work tree that is not clean: each changed file with the tool that wrote it."""
    lines = [f"{place} is not clean:"]
    for name in dirty_files(cwd):
        if glob_match(name, STEP_EVIDENCE):
            continue
        found = writer(name)
        lines.append(f"  {name}: written by {found}, which commits its own write" if found else f"  {name}: commit this change")
    return "\n".join(lines)


def subjects(ref="HEAD"):
    code, output = run(["git", "log", "--format=%H%x09%s", ref, "--"])
    if code != 0:
        return []
    return [tuple(line.split("\t", 1)) for line in output.splitlines() if "\t" in line]


def has_commit(subject):
    return any(found == subject for _, found in subjects())


def tool_git(*args):
    """Runs a Git command that commits as a tool, so the commit check accepts the tool-owned files."""
    code, output = run(["git", *args], env={TOOL_COMMIT: "1"})
    if code != 0:
        fail(f"git {' '.join(args)} failed:\n{output.strip()}")
    return output.strip()


def commit(message, paths=None, verify=True):
    """Commits as a tool. `verify=False` skips the commit hook for a commit that holds state files of a tool only."""
    options = [] if verify else ["--no-verify"]
    if paths:
        paths = [rel(path) for path in paths]
        git("add", "-A", "--", *paths)
        if git_ok("diff", "--cached", "--quiet", "--", *paths):
            return False
        tool_git("commit", *options, "-m", message, "--", *paths)
    else:
        git("add", "-A")
        if git_ok("diff", "--cached", "--quiet"):
            return False
        tool_git("commit", *options, "-m", message)
    return True


def current_version():
    text = git("show", "HEAD:CHANGELOG.md", check=False) if git_ok("cat-file", "-e", "HEAD:CHANGELOG.md") else ""
    match = re.search(r"^# v?(\d+)\.(\d+)\.(\d+)\b", text, re.M)
    if match:
        return [int(part) for part in match.groups()], text
    return [int(part) for part in str(load_project()["start_version"]).split(".")], text


def git_dir():
    facts = git_facts()
    return ROOT / (facts["dir"] if facts else git("rev-parse", "--git-dir"))


def merging():
    folder = git_dir()
    return any((folder / name).exists() for name in ("MERGE_HEAD", "rebase-merge", "rebase-apply"))


def branch():
    facts = git_facts()
    if facts is None:
        return git("symbolic-ref", "--short", "-q", "HEAD", check=False)
    if "branch" not in facts:
        facts["branch"] = git("symbolic-ref", "--short", "-q", "HEAD", check=False)
    return facts["branch"]


def milestone_branch(milestone):
    return f"milestone/{milestone['id']}-{milestone['name']}"


# the model of a provenance line: no link and no mention can form in a public text
ACTOR_MODEL = r"(?!.*//)[a-zA-Z0-9](?:[a-zA-Z0-9._:/+-]|(?<=[a-zA-Z0-9])@){0,127}"
ACTOR = rf"(?:claude|codex|antigravity|pi), {ACTOR_MODEL}, effort [a-z]{{1,16}}"


PARKED_SUBJECT = "Milestone parked: "


def parked_subject(subject):
    """Whether the subject of the last commit of a milestone branch marks a parked milestone."""
    return subject.startswith(PARKED_SUBJECT)


def milestone_branches():
    return git("branch", "--list", "milestone/*", "--format=%(refname:short)").splitlines()


_MAIN_ROOT = []


def common_dir():
    """The Git folder that the main repository and each worktree share."""
    if not _MAIN_ROOT:
        facts = git_facts()
        code, output = (0, facts["common"]) if facts else run(["git", "rev-parse", "--git-common-dir"])
        folder = (ROOT / output.strip()).resolve() if code == 0 else ROOT.resolve() / ".git"
        _MAIN_ROOT.append(folder)
    return _MAIN_ROOT[0]


def main_root():
    """The work tree of the main repository. In the worktree of a plan it differs from `ROOT`."""
    return common_dir().parent


def milestone_logs():
    """The log folder of the tools outside a plan: in the temporary folder of the milestones of the main repository.
    The milestone close removes it."""
    return main_root() / "docs" / "milestones" / "tmp" / LOG_FOLDER


def in_worktree():
    return main_root() != ROOT.resolve()


def plan_branch(plan_id):
    return f"plan/{plan_id}"


def worktree_path(plan_id):
    return main_root() / ".worktrees" / plan_id


MODEL_TIERS = ("light", "standard", "deep")
# the branch of a parked plan is trial/<label>/<plan id>
PARK_BRANCH = "trial"


def profile_in_use(project, provider):
    """The name of the profile in use of a provider and its table. The table binds each tier, and it can hold one
    table of tiers per agent. A tier table without a profile has no name."""
    table = project.get("models", {}).get(provider)
    table = table if isinstance(table, dict) else {}
    if "profile" not in table:
        return "", table
    profiles = project.get("profiles")
    found = profiles.get(table["profile"], {}).get(provider) if isinstance(profiles, dict) else None
    return str(table["profile"]), found if isinstance(found, dict) else {}


def bound_tiers(table, agent=None):
    """The binding of each tier for one agent: a tier of the table of the agent wins over the tier of the profile."""
    tiers = {tier: table[tier] for tier in MODEL_TIERS if tier in table}
    own = table.get(agent) if agent and agent not in MODEL_TIERS else None
    if isinstance(own, dict):
        tiers.update(own)
    return tiers


def model_and_effort(value):
    """The model and the effort of a tier binding. The binding is a model name, or a table with both."""
    if isinstance(value, dict):
        return value.get("model", ""), value.get("effort", "")
    return value or "", ""


def agent_bindings(source, provider, agent):
    """The models and the efforts per tier that a provider file of one agent takes from the generation source."""
    models = dict(source["models"].get(provider, {}))
    efforts = dict(source.get("efforts", {}).get(provider, {}))
    own = source.get("bound", {}).get(provider, {}).get(agent)
    if isinstance(own, dict) and agent not in MODEL_TIERS:
        for tier, value in own.items():
            models[tier], effort = model_and_effort(value)
            efforts.pop(tier, None)
            if effort:
                efforts[tier] = effort
    return models, efforts


def profile_project(strict=False):
    """The bindings of the main repository. Each worktree asks for the profile that the main repository names, so one
    switch there holds for each plan."""
    path = main_root() / "tools" / "project.toml"
    try:
        return tomllib.loads(read(path)) if path.exists() else {}
    except tomllib.TOMLDecodeError as error:
        if strict:
            fail(f"tools/project.toml: {error}")
        return {}


WIKI = ("on", "off")
WIKI_OFF = 'wiki off: tools/project.toml binds wiki = "off", or the project has no bindings and no page plan'


def wiki_off():
    """Whether the project binds `wiki = "off"`. Each wiki tool then prints one line and passes (D2446). A copy of an
    older release without bindings and without a page plan counts as off until its initialization. The checkout itself decides, so a plan
    worktree that switches the wiki on is checked before its merge."""
    path = ROOT / "tools" / "project.toml"
    try:
        project = tomllib.loads(read(path)) if path.is_file() else {}
    except tomllib.TOMLDecodeError:
        project = {}
    if "wiki" in project:
        return project["wiki"] == "off"
    return not path.exists() and not (ROOT / "docs" / "WIKI_PLAN.md").is_file()


WIKI_FOLDER = "docs/wiki"
WIKI_PLACE = "the wiki update of the plan close writes the pages (D2451)"
WIKI_PAGE = re.compile(r"docs/wiki/[^\s`'\")|<>]*\.md\b")
MARKDOWN_LINK = re.compile(r"\]\(\s*<?([^)\s>]+)")
CODE_FENCE = re.compile(r"^\s*(?:```|~~~)")


def wiki_path(name):
    return name == WIKI_FOLDER or name.startswith(WIKI_FOLDER + "/")


def wiki_link(name, line):
    for target in MARKDOWN_LINK.findall(line):
        target = re.split(r"[#?]", target)[0]
        if not target or re.match(r"[a-z][\w+.-]*:|//", target, re.I):
            continue
        if wiki_path(posixpath.normpath(posixpath.join(posixpath.dirname(name), target)).lstrip("/")):
            return True
    return False


def wiki_reference_errors(name, text, pages_only=False):
    errors, fence = [], False
    for number, line in enumerate(text.split("\n"), 1):
        if pages_only and CODE_FENCE.match(line):
            fence = not fence
        if fence or not (wiki_link(name, line) or (WIKI_PAGE.search(line) if pages_only else WIKI_FOLDER in line)):
            continue
        subject = "a wiki page" if pages_only else WIKI_FOLDER
        errors.append(f"{name}:{number}: names {subject}. The wiki is output only: name the code, the design or a rule (D2450)")
    return errors


def model_request(table, provider, agent, tier):
    model, effort = model_and_effort(bound_tiers(table, agent).get(tier))
    if provider == "codex" and model and model != "inherit" and not effort:
        effort = {"light": "low", "standard": "medium", "deep": "high"}[tier]
    if provider in ("antigravity", "pi"):
        effort = ""
    return model, effort


def asked_lines(agent, tier, project, provider=None):
    if not provider:
        providers = list(project.get("models", {}))
        if len(providers) != 1:
            return []
        provider = providers[0]
    name, table = profile_in_use(project, provider)
    model, effort = model_request(table, provider, agent, tier)
    if not model:
        return []
    return [f"{provider}: model {model}" + (f", effort {effort}" if effort else "") + (f", profile {name}" if name else "")]


def asked(plan_dir, agent, tier):
    provider = os.environ.get("SETUP_PROVIDER")
    bound = asked_lines(agent, tier, profile_project(), provider) if provider else []
    option = "" if provider else " --provider <session-provider>"
    return [*bound, f"python -m tools.routing request{option} --agent {agent} --tier {tier}"]


def asked_review(target, tier, short=False, scope=None):
    """The lines that a review start or a short check prints: the bound model and the routing command of the target."""
    provider = os.environ.get("SETUP_PROVIDER")
    bound = asked_lines("reviewer", tier, profile_project(), provider) if provider else []
    option = "" if provider else " --provider <session-provider>"
    command = f"python -m tools.routing review {target}{option}"
    lines = [*bound, command + (" --short-check" if short else "")]
    if scope and scope.startswith("security review: yes"):
        lines.append(command + " --scope security")
    return lines


def require_main():
    if in_worktree():
        fail(f"run this command in the main repository: {main_root()}")


def require_worktree(plan_id=None):
    if not in_worktree():
        place = worktree_path(plan_id) if plan_id else "the worktree of the plan"
        fail(f"run this command in {place}")


def expected_branch():
    if in_worktree():
        if ROOT.name.startswith("team-"):
            return f"team/{ROOT.name.removeprefix('team-')}"
        return plan_branch(ROOT.name)
    milestone = open_milestone()
    if milestone:
        return milestone_branch(milestone)
    # the branch of a parked milestone waits for its reopening and is no working branch
    branches = [b for b in milestone_branches() if not parked_subject(git("log", "-1", "--format=%s", b, "--", check=False))]
    return branches[0] if branches else load_project()["main_branch"]


def require_branch(expected=None):
    expected = expected or expected_branch()
    if merging():
        fail(f"unfinished merge or rebase. Finish it, then check out {expected}")
    current = branch()
    if not current:
        fail(f"detached HEAD. Check out {expected}")
    if current != expected:
        fail(f"wrong branch {current}. Check out {expected}")


def glob_match(path, pattern):
    if pattern.endswith("/"):
        pattern += "**"
    regex = ""
    index = 0
    while index < len(pattern):
        if pattern.startswith("**/", index):
            regex += "(?:.*/)?"
            index += 3
        elif pattern.startswith("**", index):
            regex += ".*"
            index += 2
        elif pattern[index] == "*":
            regex += "[^/]*"
            index += 1
        elif pattern[index] == "?":
            regex += "[^/]"
            index += 1
        else:
            regex += re.escape(pattern[index])
            index += 1
    return re.fullmatch(regex, path) is not None


def any_match(path, patterns):
    return any(glob_match(path, pattern) for pattern in patterns)


def tree_files():
    output = git("ls-files", "-co", "--exclude-standard", "-z")
    return sorted(name for name in output.split("\0") if name and (ROOT / name).is_file())


def split_row(line):
    cells = re.split(r"(?<!\\)\|", line.strip())[1:-1]
    return [cell.strip().replace("\\|", "|") for cell in cells]


def format_row(cells):
    return "|" + "".join(f" {cell.replace('|', chr(92) + '|')} |" if cell else " |" for cell in cells)


def table_span(lines, heading, path):
    start = 0
    if heading:
        if f"## {heading}" not in lines:
            fail(f"{path}: section '## {heading}' is missing")
        start = lines.index(f"## {heading}") + 1
    first = start
    while first < len(lines) and not lines[first].startswith("|"):
        if heading and lines[first].startswith("#"):
            break
        first += 1
    if first >= len(lines) or not lines[first].startswith("|"):
        fail(f"{path}: the table of '{heading or 'the file'}' is missing")
    last = first
    while last < len(lines) and lines[last].startswith("|"):
        last += 1
    return first, last


def read_table(text, heading, header, path, old_header=None, missing=""):
    lines = text.split("\n")
    first, last = table_span(lines, heading, path)
    found = split_row(lines[first])
    olds = [old_header] if old_header and isinstance(old_header[0], str) else list(old_header or [])
    if found != header and found not in olds:
        fail(f"{path}:{first + 1}: the table header must be {format_row(header)}")
    rows = []
    for number in range(first + 2, last):
        cells = split_row(lines[number])
        if len(cells) != len(found):
            fail(f"{path}:{number + 1}: the row must have {len(found)} cells")
        row = dict.fromkeys(header, missing)
        row.update(zip(found, cells))
        for name in STATE_COLUMNS & row.keys():
            row[name] = plain_state(row[name])
        rows.append(row)
    return rows


def extension_rows(path):
    rows = read_table(read(path), None, EXTENSION_HEADER, path, OLD_EXTENSION_HEADER, missing="unknown")
    for row in rows:
        if row["Source"] not in ("user", "agent", "unknown"):
            fail(f"{path}: {row['ID']} needs Source user, agent or unknown")
    return rows


# the state of a tracking table stands in bold when it is neither open nor empty
STATE_COLUMNS = {"State", "Status"}


def plain_state(cell):
    return cell[2:-2] if len(cell) > 4 and cell.startswith("**") and cell.endswith("**") else cell


def shown_state(cell):
    state = plain_state(cell)
    return state if state in ("", "open") else f"**{state}**"


def table_lines(header, rows):
    table = [format_row(header), "|" + "---|" * len(header)]
    return table + [
        format_row([shown_state(row[name]) if name in STATE_COLUMNS else row[name] for name in header])
        for row in rows
    ]


def write_table(text, heading, header, rows, path):
    lines = text.split("\n")
    first, last = table_span(lines, heading, path)
    return "\n".join(lines[:first] + table_lines(header, rows) + lines[last:])


def read_meta(text, path):
    end = text.find("\n---\n", 3)
    if not text.startswith("---\n") or end < 0:
        fail(f"{path}:1: the frontmatter is missing")
    try:
        meta = yaml.safe_load(text[4 : end + 1]) or {}
    except yaml.YAMLError as error:
        fail(f"{path}: the frontmatter is not valid YAML: {error}")
    if not isinstance(meta, dict):
        fail(f"{path}:1: the frontmatter must hold fields")
    result = {}
    for key, value in meta.items():
        if isinstance(value, list):
            result[key] = [str(item) for item in value]
        else:
            result[key] = "" if value is None else str(value)
    return result


def write_meta(text, meta):
    end = text.find("\n---\n", 3)
    lines = []
    for key, value in meta.items():
        if isinstance(value, list):
            lines.append(f"{key}: [{', '.join(value)}]")
        else:
            lines.append(f"{key}: {value}".rstrip())
    return "---\n" + "\n".join(lines) + text[end:]


def section(text, heading):
    lines = text.split("\n")
    if f"## {heading}" not in lines:
        return None
    body = []
    for line in lines[lines.index(f"## {heading}") + 1 :]:
        if line.startswith("## "):
            break
        body.append(line)
    return "\n".join(body).strip()


def parse_check(text):
    match = CHECK.match(text)
    if not match:
        return None
    return tuple(value for value in match.groups() if value is not None)


def load_project():
    if not PROJECT_FILE.exists():
        fail("not initialized, run project-init")
    try:
        return tomllib.loads(read(PROJECT_FILE))
    except tomllib.TOMLDecodeError as error:
        fail(f"tools/project.toml: {error}")


def build_env(project=None):
    """The environment of a build, lint or test command: the variables of `build_cache` in the bindings point each
    worktree to one shared build cache. A wrapper program that the path does not hold is left out with a notice, so
    the build runs without the cache. None without that table."""
    import shutil

    cache = dict((project or load_project()).get("build_cache", {}))
    for key in [key for key in cache if key.endswith("_WRAPPER")]:
        if not shutil.which(cache[key]):
            print(f"build cache: {cache[key]} is not on the path, the build runs without {key}", file=sys.stderr)
            del cache[key]
    return {**os.environ, **cache} if cache else None


def command_table():
    """The named commands of the project: the commands of each project and those of its bindings."""
    return {**BUILTIN_COMMANDS, **load_project().get("commands", {})}


def missing_command(acceptance):
    """The name of the command of an acceptance that has no binding, or None."""
    check = parse_check(acceptance)
    return check[1] if check and check[0] == "COMMAND" and check[1] not in command_table() else None


def milestone_files():
    files = list(MILESTONES.glob("M*.md")) + list((MILESTONES / "archive").glob("M*.md"))
    return sorted(files, key=lambda path: path.name)


def load_milestone(path):
    path = Path(path)
    name = rel(path)
    match = MILESTONE_FILE.match(path.name)
    if not match:
        fail(f"{name}: the file name must have the form M[NNN]-[NAME].md")
    text = read(path)
    meta = read_meta(text, name)
    for key in ("id", "name", "status", "created", "closed"):
        if key not in meta:
            fail(f"{name}: the frontmatter field '{key}' is missing")
    if (meta["id"], meta["name"]) != match.groups():
        fail(f"{name}: the fields id and name must match the file name")
    if meta["status"] not in ("draft", "open", "closed"):
        fail(f"{name}: status must be draft, open or closed")
    return {
        "path": path,
        "rel": name,
        "text": text,
        "meta": meta,
        "id": meta["id"],
        "name": meta["name"],
        "archived": path.parent.name == "archive",
        "features": read_table(text, "Features", FEATURE_HEADER, name),
        "bugs": read_table(text, "Bugs", BUG_HEADER, name, OLD_BUG_HEADERS),
        "records": record_lines(text, name, MILESTONE_RECORD_TYPES),
    }


def record_lines(text, name, record_types):
    """The record lines of the optional section Records of a milestone file as type, ids and date."""
    lines = text.split("\n")
    if "## Records" not in lines:
        return []
    records = []
    for number in range(lines.index("## Records") + 1, len(lines)):
        if lines[number].startswith("## "):
            break
        if not lines[number].strip():
            continue
        tokens = lines[number].removeprefix("- ").split()
        found = None
        for record_type in record_types:
            size = len(record_type.split())
            if tokens[:size] == record_type.split() and len(tokens) > size and DATE.match(tokens[-1]):
                found = {"type": record_type, "ids": tokens[size:-1], "date": tokens[-1]}
                break
        if not found:
            fail(f"{name}:{number + 1}: not a record line of the form - <type> <ids> <date>")
        records.append(found)
    return records


def add_milestone_record(milestone, record_type, *ids):
    """Appends a record line to the section Records of a milestone file. The first record adds the section."""
    line = "- " + " ".join([record_type, *ids, today()])
    text = milestone["text"].rstrip("\n")
    if "\n## Records" not in text:
        text += "\n\n## Records"
    milestone["text"] = text + "\n" + line + "\n"
    milestone["records"].append({"type": record_type, "ids": list(ids), "date": today()})


def save_milestone(milestone):
    text = write_meta(milestone["text"], milestone["meta"])
    text = write_table(text, "Features", FEATURE_HEADER, milestone["features"], milestone["rel"])
    text = write_table(text, "Bugs", BUG_HEADER, milestone["bugs"], milestone["rel"])
    milestone["text"] = text
    write(milestone["path"], text)


def document_title(document):
    """The title after the milestone or plan id in the heading."""
    prefix = f"# {document['id']} "
    return next((line[len(prefix):].strip() for line in document["text"].splitlines() if line.startswith(prefix)), "")


def milestone_title(milestone):
    return document_title(milestone) or milestone["name"]


def milestones():
    return [load_milestone(path) for path in milestone_files()]


def open_milestone():
    found = [m for m in milestones() if m["meta"]["status"] == "open" and not m["archived"]]
    if len(found) > 1:
        fail("two milestone files have status open: " + " ".join(m["id"] for m in found))
    return found[0] if found else None


def find_milestone(milestone_id):
    for milestone in milestones():
        if milestone["id"] == milestone_id:
            return milestone
    fail(f"milestone {milestone_id} does not exist")


def plan_dirs():
    folders = [p for p in PLANS.glob("M*") if p.is_dir()] + [p for p in (PLANS / "archive").glob("M*") if p.is_dir()]
    return sorted(folders, key=lambda path: path.name)


def load_plan(folder):
    folder = Path(folder)
    name = rel(folder / "plan.md")
    match = PLAN_DIR.match(folder.name)
    if not match:
        fail(f"{rel(folder)}: the folder name must have the form M[NNN]-P[NNN]-[NAME]")
    if not (folder / "plan.md").exists():
        fail(f"{name}: the file is missing")
    text = read(folder / "plan.md")
    meta = read_meta(text, name)
    for key in ("id", "milestone", "type", "done", "status", "closed"):
        if key not in meta:
            fail(f"{name}: the frontmatter field '{key}' is missing")
    if meta["id"] != f"{match.group(1)}-{match.group(2)}" or meta["milestone"] != match.group(1):
        fail(f"{name}: the fields id and milestone must match the folder name")
    if meta["type"] not in PLAN_TYPES:
        fail(f"{name}: type must be feature, fix or refactor")
    field = "bugs" if meta["type"] == "fix" else "features"
    other = "bugs" if field == "features" else "features"
    if other in meta or not isinstance(meta.get(field), list):
        fail(f"{name}: a {meta['type']} plan holds its ids in the list field '{field}'")
    if meta["status"] not in ("draft", "in progress", "blocked", "closed"):
        fail(f"{name}: status must be draft, in progress, blocked or closed")
    if not isinstance(meta["done"], list):
        meta["done"] = []
    progress = folder / "progress.md"
    return {
        "dir": folder,
        "rel": rel(folder),
        "path": folder / "plan.md",
        "text": text,
        "meta": meta,
        "id": meta["id"],
        "field": field,
        "ids": meta[field],
        "archived": folder.parent.name == "archive",
        "steps": read_table(text, "Steps", STEP_HEADER, name, OLD_STEP_HEADER),
        "fixes": read_table(text, "Fix steps", FIX_HEADER, name),
        "progress": read_table(read(progress), None, PROGRESS_HEADER, rel(progress)) if progress.exists() else [],
    }


EDIT_SUBJECT = re.compile(r"Approval recorded: (\S+) edit")
# the subject of the approval of a write to a file or a folder of the design; the path can hold a space
DESIGN_SUBJECT = re.compile(r"Approval recorded: (docs/design/\S.*) edit", re.IGNORECASE)


def edit_target(subject):
    """The plan or milestone id that an approved edit opens, from the subject of the `HEAD` commit, or None. The lift
    holds while the approval commit is `HEAD`, so the next commit ends it."""
    match = EDIT_SUBJECT.fullmatch(subject.strip())
    return match.group(1) if match else None


def edit_files(target):
    """The files that an approved edit of `target` opens: the plan file with its progress file and its implementation
    file, or the milestone file with `PROGRESS.md`."""
    if re.fullmatch(r"M\d{3}", target):
        return [find_milestone(target)["rel"], rel(MILESTONES / "PROGRESS.md")]
    plan = next((plan for plan in plans() if plan["id"] == target and not plan["archived"]), None)
    if not plan:
        return []
    extra = [f"{plan['rel']}/implementation.md"] if (plan["dir"] / "implementation.md").exists() else []
    return [f"{plan['rel']}/plan.md", f"{plan['rel']}/progress.md", *extra]


def lifted_files():
    """The target and the files of the approved edit that `HEAD` holds, or (None, [])."""
    target = edit_target(git("log", "-1", "--format=%s", check=False))
    if not target:
        return None, []
    try:
        return target, edit_files(target)
    except Fail:
        return target, []


def stopped_ids(problems):
    """The ids that the user stopped in a plan: they stay open in the milestone. The record is
    `plan stopped <ids> reason: <reason>`."""
    found = set()
    for record in problems.records:
        if record["type"] == "plan stopped" and "reason:" in record["ids"]:
            found |= set(record["ids"][: record["ids"].index("reason:")])
    return found


def save_plan(plan):
    text = write_meta(plan["text"], plan["meta"])
    text = write_table(text, "Fix steps", FIX_HEADER, plan["fixes"], plan["rel"])
    plan["text"] = text
    write(plan["path"], text)
    if plan["progress"]:
        write(plan["dir"] / "progress.md", "\n".join(table_lines(PROGRESS_HEADER, plan["progress"])) + "\n")


def plans():
    return [load_plan(folder) for folder in plan_dirs()]


def active_plans():
    """Each plan in progress or blocked that this work tree holds."""
    return [p for p in plans() if not p["archived"] and p["meta"]["status"] in ("in progress", "blocked")]


def merged(plan_id):
    """Whether the milestone branch holds the squash commit of the plan."""
    return has_commit(f"Plan merged: {plan_id}")


def active_plan():
    """The plan of this work tree: in a worktree the plan of its branch, in the main repository the plan in close."""
    found = active_plans()
    if in_worktree():
        own = [p for p in found if plan_branch(p["id"]) == branch()]
        return own[0] if own else None
    closing = [p for p in found if merged(p["id"])]
    if len(closing) > 1:
        fail("two plans are in close: " + " ".join(p["id"] for p in closing))
    return closing[0] if closing else None


def require_plan():
    plan = active_plan()
    if not plan and in_worktree():
        fail(f"the branch {branch() or 'detached HEAD'} has no active plan")
    if not plan:
        names = " ".join(p["id"] for p in active_plans())
        fail(f"no plan is in close. Active plans: {names or 'none'}. Work on a plan in its worktree")
    return plan


def dependency_rows():
    """The dependency rows of the architecture file, or no row when the project has no such file."""
    path = DOCS / "ARCHITECTURE.md"
    if not path.exists():
        return []
    return read_table(read(path), "Dependencies", DEPENDENCY_HEADER, rel(path), OLD_DEPENDENCY_HEADER)


def dependency_errors(cell, name):
    """The errors of the Dependencies cell of a step: it holds `none` or dependency ids of the architecture file."""
    known = {row["ID"] for row in dependency_rows()}
    ids = cell.split()
    if not ids:
        return [f"{name}: the Dependencies cell is empty, write the ids or 'none'"]
    if ids == ["none"]:
        return []
    return [f"{name}: {item} is not a dependency id of docs/ARCHITECTURE.md" for item in ids if item not in known]


def all_steps(plan):
    return plan["steps"] + plan["fixes"]


def required_steps(plan, milestone):
    if plan["field"] == "features":
        dropped = {row["ID"] for row in milestone["features"] if row["State"] == "dropped"}
        return [step for step in all_steps(plan) if step["Feature"] not in dropped]
    known = {row["ID"] for row in milestone["bugs"]} | set(plan["meta"]["done"])
    return [step for step in all_steps(plan) if step["Feature"] in known]


def dropped_ids(problems):
    """The ids that the user dropped for this plan in its worktree. The merge writes the drop to the milestone."""
    return {r["ids"][1] for r in problems.records if r["type"] == "plan unblocked" and r["ids"][:1] == ["drop"] and len(r["ids"]) > 1}


def open_steps(plan, milestone, problems=None):
    dropped = dropped_ids(problems) | stopped_ids(problems) if problems else set()
    required = {step["Step"] for step in required_steps(plan, milestone) if step["Feature"] not in dropped}
    return [row["Step"] for row in plan["progress"] if row["Step"] in required and row["State"] != "complete"]


def next_id(prefix, used, width=2):
    numbers = [int(re.sub(r"\D", "", item.split("-")[0])) for item in used]
    return f"{prefix}{max(numbers, default=0) + 1:0{width}d}"


def find_step(plan, step_id):
    for step in all_steps(plan):
        if step["Step"] == step_id:
            return step
    fail(f"{plan['rel']}/plan.md: step {step_id} does not exist")


def progress_row(plan, step_id):
    for row in plan["progress"]:
        if row["Step"] == step_id:
            return row
    fail(f"{plan['rel']}/progress.md: step {step_id} does not exist")


class Problems:
    def __init__(self, plan):
        self.path = plan["dir"] / "problems.md"
        self.rel = rel(self.path)
        self.rows, self.records, self.header = [], [], PROBLEM_HEADER
        if not self.path.exists():
            if plan.get("archived"):
                self.text = ""
                return
            fail(f"{self.rel}: the file is missing")
        self.text = read(self.path)
        self.rows = read_table(self.text, "Problems", PROBLEM_HEADER, self.rel, [OLD_PROBLEM_HEADER, TOPIC_PROBLEM_HEADER, EVIDENCE_PROBLEM_HEADER])
        lines = self.text.split("\n")
        if split_row(lines[table_span(lines, "Problems", self.rel)[0]]) == OLD_PROBLEM_HEADER:
            self.header = OLD_PROBLEM_HEADER
        if "## Records" not in lines:
            fail(f"{self.rel}: section '## Records' is missing")
        for number in range(lines.index("## Records") + 1, len(lines)):
            if lines[number].strip():
                self.records.append(self.parse(lines[number], number + 1))
        for row in self.rows:
            errors = row_errors(row, self.header)
            if errors:
                fail(f"{self.rel}: problem {row['ID']}: {errors[0]}")

    def parse(self, line, number):
        tokens = line.removeprefix("- ").split()
        for record_type in RECORD_TYPES:
            size = len(record_type.split())
            if tokens[:size] == record_type.split() and len(tokens) > size and DATE.match(tokens[-1]):
                if record_type in ON_DEMAND_RECORDS:
                    match = re.fullmatch(rf"- {record_type} (\S+) (.+) (\S+) {tokens[-1]}", line)
                    if not match:
                        break
                    return {"type": record_type, "ids": list(match.groups()), "date": tokens[-1]}
                return {"type": record_type, "ids": tokens[size:-1], "date": tokens[-1]}
        fail(f"{self.rel}:{number}: not a record line of the form - <type> <ids> <date>")

    def record(self, record_type, *ids):
        line = "- " + " ".join([record_type, *ids, today()])
        self.text = self.text.rstrip("\n") + "\n" + line + "\n"
        self.records.append({"type": record_type, "ids": list(ids), "date": today()})

    def last(self, record_types, first_id=None):
        for record in reversed(self.records):
            if record["type"] in record_types and (first_id is None or record["ids"][:1] == [first_id]):
                return record
        return None

    def count_since(self, record_type, boundaries, first_id=None):
        count = 0
        for record in self.records:
            if first_id is not None and record["ids"][:1] != [first_id]:
                continue
            if record["type"] in boundaries:
                count = 0
            elif record["type"] == record_type:
                count += 1
        return count

    def save(self):
        self.text = write_table(self.text, "Problems", self.header, self.rows, self.rel)
        write(self.path, self.text)


SEVERITIES = ("Important", "Nit", "Pre-existing")
# the answers that an agent writes with the answer command, and the answers that only a state tool writes
CATEGORIES = "wrong|intentional|prevented|immaterial"
CLOSED_ANSWER = f"closed <{CATEGORIES}> <reason>"
AGENT_ANSWER = re.compile(r"^(fixed \S+|closed (" + CATEGORIES + r") \S.*|bug \S+|project (?:rule|binding|feature) \S.*|finding (?:A\d+|#[1-9][0-9]*|draft-[a-z0-9](?:[a-z0-9-]{0,30}[a-z0-9])?))$")
TOOL_ANSWERS = ("reverted", "user ", "fix ")
CHECK_CELL = re.compile(r"^(confirmed|re-raised \S.*|carried N\d{2})$")
PROBLEM_EVIDENCE = re.compile(r"^evidence/N\d{2}\.\w+$")


def row_errors(row, header=PROBLEM_HEADER):
    """The errors of one problem row, each with the rule that it breaks."""
    errors = []
    if not PROBLEM_ID.match(row["ID"]):
        errors.append("D900: the id must have the form N[NN]")
    if row["Step"] != "plan" and not STEP_ID.match(row["Step"]):
        errors.append("D900: Step must be a step id or 'plan'")
    # a stored row keeps its round when the binding of the round cap gets lower: the cap holds where a round starts
    if not re.fullmatch(r"[1-9]\d*", row["Round"]):
        errors.append("D1003: Round must be a number from 1 on")
    if row["Severity"] not in SEVERITIES:
        errors.append("docs/rulesets/REVIEW_RULES.md, Problem format: Severity must be Important, Nit or Pre-existing")
    for cell in ("Rule", "Location", "Trigger", "Class", "Fix"):
        if not row[cell]:
            errors.append(f"docs/rulesets/REVIEW_RULES.md, Problem format: the cell {cell} is empty")
    if "Topic" in header and not TEXT_LIMITS["topic"][0] <= words(row["Topic"]) <= TEXT_LIMITS["topic"][1]:
        errors.append("D907: Topic must have one or two words")
    if row.get("Evidence") and not PROBLEM_EVIDENCE.match(row["Evidence"]):
        errors.append("D910: Evidence must be empty or 'evidence/<problem id>.<extension>'")
    if row.get("Cause") and row["Cause"] not in CAUSES:
        errors.append(f"docs/rulesets/REVIEW_RULES.md, Problem format: Cause must be one of {', '.join(CAUSES)}")
    answer = row["Answer"]
    if answer and not (AGENT_ANSWER.match(answer) or answer == "reverted" or re.match(r"^(user \S.*|fix \S+)$", answer)):
        errors.append(f"D902: Answer must be 'fixed <commit>' or '{CLOSED_ANSWER}'")
    if row["Check"] and not CHECK_CELL.match(row["Check"]):
        errors.append("D904: Check must be 'confirmed', 're-raised <trigger>' or 'carried <id>'")
    return errors


def settled(row):
    return row["Severity"] == "Pre-existing" or row["Answer"].startswith(TOOL_ANSWERS)


# a review has max `max_review_rounds` rounds, default 3; a further round runs only when the round before posted an
# Important problem or a check re-raised a problem
DEFAULT_ROUNDS = 3


def max_rounds(project=None):
    """The `max_review_rounds` binding, the default without a valid value. `project.py` reports an invalid value."""
    if project is None:
        try:
            project = tomllib.loads(read(PROJECT_FILE)) if PROJECT_FILE.exists() else {}
        except tomllib.TOMLDecodeError:
            project = {}
    value = project.get("max_review_rounds", DEFAULT_ROUNDS)
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 1 else DEFAULT_ROUNDS


def posted_important(rows, round_number):
    return any(row["Round"] == str(round_number) and row["Severity"] == "Important" for row in rows)


def further_round(rows, round_number):
    """Whether a review round may follow round `round_number`: it posted an Important problem, or a problem that no
    tool settled has the check re-raised, which the gate sends to a further round."""
    return posted_important(rows, round_number) or any(row["Check"].startswith("re-raised") and not settled(row) for row in rows)


def problem_errors(rows, hint, held, limit=None):
    """The gate errors of the problem rows of one subject after `held` review rounds."""
    errors = []
    last = held >= (limit or max_rounds())
    by_id = {row["ID"]: row for row in rows}
    for row in rows:
        if settled(row):
            continue
        important = row["Severity"] == "Important"
        if not row["Answer"]:
            errors.append(f"{row['ID']}: the problem has no answer")
        elif row["Check"].startswith("carried"):
            # a later row carries the re-raised trigger: the problem closes with the confirmed answer of that row
            carrier = by_id.get(row["Check"].split()[1])
            if not carrier or not carrier["Answer"] or carrier["Check"] != "confirmed":
                errors.append(f"{row['ID']}: {row['Check']} needs an answer of that row and the check confirmed")
        elif row["Check"].startswith("re-raised"):
            if important and last:
                errors.append(f"{row['ID']}: Important problem re-raised in round {held}: {hint}")
            elif important or row["Answer"].startswith("closed"):
                errors.append(f"{row['ID']}: the problem was re-raised, fix it and run round {held + 1}")
        elif important and not row["Check"]:
            if row["Round"] == str(held) and last:
                errors.append(f"{row['ID']}: Important problem posted in round {held}: {hint}")
            elif row["Round"] == str(held):
                errors.append(f"{row['ID']}: the fix of an Important problem has no check, run round {held + 1}")
            else:
                errors.append(f"{row['ID']}: the answer has no check, run the review again")
    return errors


def open_important(rows, held, limit=None):
    """The Important problems that stay open after `held` rounds: unanswered, re-raised in the last round, or
    posted in the last round without the short check of their fix."""
    last = held >= (limit or max_rounds())
    return [
        row["ID"]
        for row in rows
        if not settled(row)
        and row["Severity"] == "Important"
        and (not row["Answer"] or (last and (row["Check"].startswith("re-raised") or (row["Round"] == str(held) and not row["Check"]))))
    ]


def setup_patterns():
    """The setup paths of `docs/rulesets/REVIEW_RULES.md`: a plan never changes one."""
    review = DOCS / "rulesets" / "REVIEW_RULES.md"
    return [row["Path"] for row in read_table(read(review), "Setup paths", ["Path"], rel(review))]


def approval_patterns():
    """The approval paths of `docs/rulesets/REVIEW_RULES.md`, the `Compatible` paths of `DEPLOYMENT.md` and the pipeline file."""
    review = DOCS / "rulesets" / "REVIEW_RULES.md"
    patterns = [row["Path"] for row in read_table(read(review), "Approval paths", ["Path"], rel(review))]
    deployment = ROOT / "DEPLOYMENT.md"
    if deployment.exists():
        header = ["Path", "What must stay compatible"]
        patterns += [row["Path"] for row in read_table(read(deployment), "Compatible", header, "DEPLOYMENT.md")]
    if PROJECT_FILE.exists() and load_project().get("ci", "none") != "none":
        patterns.append(load_project()["ci"])
    return patterns


def changed_since(base):
    names = set(git("diff", "--name-only", base).splitlines())
    names |= set(git("ls-files", "-o", "--exclude-standard").splitlines())
    return sorted(names)


def plan_ranges(base, cwd=None):
    """The changes of the plan itself since `base`, as (from, to, names): its commits before and after each sync of the
    milestone branch, and each file of a sync that git could not merge alone. `to` None is the working tree, `names`
    None is each file. A file that a sync brought in, also one that git merged cleanly from both sides, belongs to the
    plan that made the other side."""

    def lines(*args):
        code, output = run(["git", *args], cwd=cwd)
        if code != 0:
            fail(f"git {' '.join(args)} failed:\n{output.strip()}")
        return output.splitlines()

    def content(revision, name):
        result = subprocess.run(["git", "cat-file", "blob", f"{revision}:{name}"], cwd=cwd or ROOT, capture_output=True)
        return result.stdout if result.returncode == 0 else None

    def resolved(name, merge, ours, theirs):
        """True when the sync result of `name` is not the side of the milestone branch nor the clean merge of git."""
        result = content(merge, name)
        if result == content(theirs, name):
            return False
        sides = [content(ours, name), content(lines("merge-base", ours, theirs)[0], name), content(theirs, name)]
        if None in sides:
            return True
        with tempfile.TemporaryDirectory() as folder:
            paths = [Path(folder) / side for side in ("ours", "base", "theirs")]
            for path, side in zip(paths, sides):
                path.write_bytes(side)
            merged = subprocess.run(["git", "merge-file", "-p", *map(str, paths)], cwd=cwd or ROOT, capture_output=True)
        return merged.returncode != 0 or merged.stdout != result

    ranges, start = [], base
    for merge, ours, theirs, *_ in (line.split() for line in lines("log", "--first-parent", "--merges", "--reverse", "--format=%H %P", f"{base}..HEAD")):
        ranges.append((start, ours, None))
        ranges.append((ours, merge, [name for name in lines("diff", "--name-only", ours, merge) if resolved(name, merge, ours, theirs)]))
        start = merge
    return ranges + [(start, None, None)]


def plan_diff(base, options=(), cwd=None):
    """The diff of the plan itself since `base` with the git diff `options`, without the content of each sync."""
    parts = []
    for start, end, names in plan_ranges(base, cwd):
        if names == []:
            continue
        code, output = run(["git", "diff", *options, start, *([end] if end else []), *(["--", *names] if names else [])], cwd=cwd)
        if code != 0:
            fail(f"git diff {start} {end or ''} failed:\n{output.strip()}")
        parts.append(output)
    return "".join(parts)


def plan_changes(base, cwd=None):
    """The files that the plan itself changed since `base`, as `plan_ranges` gives them, and each new untracked file."""
    code, output = run(["git", "ls-files", "-o", "--exclude-standard"], cwd=cwd)
    if code != 0:
        fail(f"git ls-files failed:\n{output.strip()}")
    return sorted(set(output.splitlines()) | set(plan_diff(base, ["--name-only"], cwd).splitlines()))


def protected_changes(target, base):
    """The approval paths that a step or a plan close changed since `base`. A step counts the changes of its plan
    only, a close each change since the merge."""
    patterns = approval_patterns()
    names = changed_since(base) if target == "close" else plan_changes(base)
    return [name for name in names if any_match(name, patterns)]


def setup_changes(names):
    """The setup paths among `names`; an approval path is no setup path."""
    setup, approval = setup_patterns(), approval_patterns()
    return [name for name in names if any_match(name, setup) and not any_match(name, approval)]


def setup_errors(base, cwd=None):
    """The refusal of the setup paths that the plan itself changed since `base`. An approval does not lift it."""
    touched = setup_changes(plan_changes(base, cwd))
    if not touched:
        return []
    return [f"a plan never changes a setup path ({' '.join(touched)}): undo the change and add a row with the prefix Setup: to extensions.md"]


def wiki_step_errors(base, cwd=None):
    touched = [name for name in plan_changes(base, cwd) if wiki_path(name)]
    if not touched:
        return []
    return [f"a step never changes {WIKI_FOLDER} ({' '.join(touched)}): undo the change, {WIKI_PLACE}"]


def close_setup_errors(base, cwd=None):
    """The refusal of the setup paths that changed since the `Plan merged:` commit `base`, committed or not."""
    names = set()
    for args in (["diff", "--name-only", base], ["ls-files", "-o", "--exclude-standard"]):
        code, output = run(["git", *args], cwd=cwd)
        if code != 0:
            fail(f"git {' '.join(args)} failed:\n{output.strip()}")
        names |= set(output.splitlines())
    touched = setup_changes(sorted(names))
    if not touched:
        return []
    return [f"a setup path changed after the merge of the plan ({' '.join(touched)}): revert it and use setup-finding"]


def approval_errors(plan, problems, target, base):
    touched = protected_changes(target, base)
    if not touched:
        return []
    record = problems.last(("approved", "rejected"), target)
    command = f"python -m tools.approve {plan['id']} {target}"
    if not record or record["type"] != "approved":
        return [f"approval paths changed without approval ({' '.join(touched)}): run {command}"]
    stale = [name for name in touched if not git_ok("diff", "--quiet", record["ids"][1], "--", name)]
    if stale:
        return [f"approval paths changed after the approval ({' '.join(stale)}): run {command} again"]
    return []


def ask(question, answer=None):
    if answer is None:
        fail(f"{question}\nAsk the user, then run the command again with --answer yes or --answer no")
    answer = answer.strip().lower()
    if answer not in ("yes", "no", "y", "n"):
        fail("the answer must be yes or no")
    return answer.startswith("y")


# the records of a manual check; a record of the current form ends with the name of the check and the checked commit
MANUAL_RECORDS = ("manual passed", "manual failed", "plan manual passed", "plan manual failed", "milestone manual passed", "milestone manual failed")
ON_DEMAND_RECORDS = ("on demand passed", "on demand failed")
# the records of a run of the whole suite and of a command, each with the name of the check and the commit of the run
RUN_RECORDS = {"SUITE": ("suite passed", "suite failed"), "COMMAND": ("command passed", "command failed")}
# the subject of the commit of a run record before the plan id, and the file of the plan evidence that names each test of the last recorded suite pass
RUN_SUBJECT = "Test run recorded: "
SUITE_TESTS = "suite-passed.txt"
# the files that the tools write as their records: a change of one of them leaves a recorded pass of a test run in force
BOOKKEEPING = [
    "docs/plans/*/plan.md",
    "docs/plans/*/progress.md",
    "docs/plans/*/problems.md",
    "docs/plans/*/evidence/**",
    "docs/plans/archive/**",
    "docs/milestones/M*.md",
    "docs/milestones/PROGRESS.md",
    "docs/milestones/evidence/**",
    "docs/milestones/archive/**",
    "docs/memories/**",
    "docs/MEMORY.md",
    "docs/IDEAS.md",
]
SETUP_PATHS = ["tools/**", ".agents/**", "AGENTS.md", ".claude/**", ".codex/**", ".pi/extensions/setup-hooks.ts", ".pi/settings.json", ".pi/mcp.json", "CLAUDE.md", ".mcp.json", ".vale.ini"]


def product_files(names, folders):
    """The names of product files: each file outside `docs/` and the setup, except a Markdown file, and each file in a
    folder of a manual check, also under `docs/`."""
    patterns = [folder.rstrip("/") + "/" for folder in folders]
    own = [name for name in names if not name.startswith(("docs/", "experiments/")) and not name.endswith(".md") and not any_match(name, SETUP_PATHS)]
    return sorted(set(own) | {name for name in names if any_match(name, patterns)})


def input_changes(names, project, check):
    """The names that match a glob of the declared input files of the on-demand check `check`, or None for a check
    without such a declaration in `on_demand_inputs` of the bindings."""
    inputs = project.get("on_demand_inputs", {}).get(check) if check else None
    return None if inputs is None else sorted(name for name in names if any_match(name, inputs))


def input_errors(project):
    """The error of a table `on_demand_inputs` that does not map names of `on_demand` to lists of globs."""
    inputs, own = project.get("on_demand_inputs", {}), project.get("on_demand", [])

    def globs(value):
        return isinstance(value, list) and bool(value) and all(isinstance(item, str) and item for item in value)

    if isinstance(inputs, dict) and isinstance(own, list) and all(name in own and globs(value) for name, value in inputs.items()):
        return []
    return ["tools/project.toml: [on_demand_inputs] maps a name of on_demand to a list of globs of its input files"]


def product_changes(commit_hash, check=None):
    """The product files that changed since a commit, committed or not. `manual_check_folders` of the bindings names
    the folders of the manual checks. For a check `check` with globs in `on_demand_inputs` of the bindings, the changed
    files that match one of those globs instead."""
    names = changed_names(commit_hash)
    project = load_project()
    declared = input_changes(names, project, check)
    return product_files(names, project.get("manual_check_folders", [])) if declared is None else declared


def changed_names(commit_hash):
    return set(git("diff", "--name-only", commit_hash).splitlines()) | set(git("ls-files", "-o", "--exclude-standard").splitlines())


def pass_files(names):
    """The names that end a recorded pass of a test run: each file that is no bookkeeping file of the tools."""
    return sorted(name for name in names if not any_match(name, BOOKKEEPING))


def pass_changes(commit_hash):
    return pass_files(changed_names(commit_hash))


def earlier_pass(all_problems, name, types=MANUAL_RECORDS):
    """The newest record of `types` of the check `name` that names its commit, and the files that changed since that
    commit and end the pass. For a run of the suite or of a command these are the files of `pass_files`, for an
    on-demand check with declared inputs its changed input files, else the product files. A failed record or no record
    gives (None, [])."""
    found = []
    for problems in all_problems:
        for record in problems.records:
            ids = record["ids"]
            if record["type"] in types and len(ids) >= 2 and ids[-2] == name and re.fullmatch(r"[0-9a-f]{7,40}", ids[-1]):
                code, stamp = run(["git", "log", "-1", "--format=%ct", ids[-1]])
                if code == 0 and stamp.strip().isdigit():
                    found.append((int(stamp.strip()), len(found), record))
    if not found:
        return None, []
    record = max(found, key=lambda item: item[:2])[2]
    if not record["type"].endswith("passed"):
        return None, []
    if types in RUN_RECORDS.values():
        return record, pass_changes(record["ids"][-1])
    return record, product_changes(record["ids"][-1], name if types == ON_DEMAND_RECORDS else None)


def manual_pass(all_problems, name, answer):
    from tools.check_package import binding

    record, changed = earlier_pass(all_problems, name) if answer is None else (None, [])
    if not record or changed:
        binding()
    return record, changed


def manual_answer(all_problems, name, question, answer):
    """Whether the manual check `name` passed, and the earlier record if it holds. Without `--answer`, an earlier pass holds
    while no product file changed since its commit. After such a change, the question names the changed files."""
    record, changed = manual_pass(all_problems, name, answer)
    if record and not changed:
        return True, record
    if record:
        question += f"\nThe pass at {record['ids'][-1]} no longer holds, these files changed since: {' '.join(changed)}"
    return ask(question, answer), None


def user_reason(answer, question, limit=RECORD_WORDS):
    """The reason of the user that `--answer` passes. The permission rule on `--answer` makes it the user key."""
    if answer is None:
        fail(f'{question}\nAsk the user, then run the command again with --answer "<answer of the user>"')
    text = " ".join(answer.split())
    if not 1 <= words(text) <= limit or "|" in text:
        fail(f"the answer of the user must have 1 to {limit} words and no '|'")
    return text


def take_option(args, name):
    if name in args:
        index = args.index(name)
        if index + 1 >= len(args):
            fail(f"{name} needs a value")
        value = args[index + 1]
        del args[index : index + 2]
        return value
    return None


def stop_package(folder):
    """Stops only the processes whose program file lies in the folder of the package, so the close can remove it. A
    program of the same name in another package keeps running."""
    from tools.check_package import package_processes, stop

    folder = Path(folder)
    if folder.exists():
        stop(package_processes(folder))


def hook_input():
    try:
        data = json.loads(sys.stdin.read())
    except (json.JSONDecodeError, OSError):
        return {}
    return data if isinstance(data, dict) else {}


def outside(name):
    return os.path.isabs(name)


def setup_root(path):
    """The root of the main repository or of one of its worktrees that holds `path`: the first folder upward that holds
    the tools of the setup. None for a path outside of them, also for a path in another repository."""
    folder = Path(os.path.abspath(path))
    for candidate in [folder, *folder.parents]:
        if (candidate / "tools" / "_lib.py").is_file():
            candidate = candidate.resolve()
            main_folder = main_root()
            return candidate if candidate == main_folder or candidate.parent == main_folder / ".worktrees" else None
    return None


def split_hook(module, args, data, argv=()):
    """Runs the hook `module` with `args` in the root of each path of an agent write that lies in another worktree of
    this repository, or in the main repository. A write without an agent keeps the root of the session. Returns the
    highest exit code of those runs and the paths of this root, as `hook_paths` gives them."""
    paths = hook_paths(list(argv), data)
    if not data.get("agent_id") or os.environ.get(HOOK_PATHS):
        return 0, paths
    own, local, foreign = ROOT.resolve(), [], {}
    for name, access in paths:
        root = setup_root(os.path.join(ROOT, name))
        if root is None or root == own:
            local.append((name, access))
        else:
            foreign.setdefault(root, []).append((os.path.abspath(os.path.join(ROOT, name)), access))
    code = 0
    for root, found in foreign.items():
        result = subprocess.run(
            [sys.executable, "-m", f"tools.{module}", *args],
            cwd=root,
            input=json.dumps(data).encode("utf-8"),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env={**os.environ, HOOK_PATHS: json.dumps(found)},
        )
        sys.stdout.write(result.stdout.decode("utf-8", errors="replace"))
        sys.stderr.write(result.stderr.decode("utf-8", errors="replace"))
        code = max(code, result.returncode)
    return code, local


# a hook that runs in the root of a write gets the paths of that root in this variable
HOOK_PATHS = "SETUP_HOOK_PATHS"


def hook_paths(argv, data=None):
    base = ROOT
    if argv:
        found = [(name, "write") for name in argv]
    elif os.environ.get(HOOK_PATHS):
        found = [tuple(item) for item in json.loads(os.environ[HOOK_PATHS])]
    else:
        data = hook_input() if data is None else data
        base = data.get("cwd") or ROOT
        values = data.get("tool_input") or data.get("args") or {}
        found = []
        for key in ("file_path", "filePath", "path"):
            if isinstance(values.get(key), str):
                found.append((values[key], "write"))
        for key in ("command", "patchText", "patch"):
            patch = values.get(key)
            if isinstance(patch, str) and "*** Begin Patch" in patch:
                for match in re.finditer(r"^\*\*\* (Add File|Update File|Delete File|Move to): (.+)$", patch, re.M):
                    access = {"Delete File": "delete", "Move to": "move"}.get(match.group(1), "write")
                    found.append((match.group(2).strip(), access))
                for match in re.finditer(r"^\*\*\* Update File: (.+)\n\*\*\* Move to: ", patch, re.M):
                    found.append((match.group(1).strip(), "move"))
    result = []
    for name, access in found:
        path = os.path.abspath(os.path.join(base, name))
        try:
            relative = os.path.relpath(path, ROOT).replace("\\", "/")
        except ValueError:
            relative = ".."
        result.append((path.replace("\\", "/") if relative.startswith("..") else relative, access))
    return result
