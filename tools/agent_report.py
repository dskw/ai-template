"""The report gate of an agent task: saves the report of an agent while no run of its worktree is active and its
worktree holds no uncommitted change, and the hooks of a provider that check the same before a subagent stops."""

import datetime
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from tools._lib import ROOT, Fail, active_plan, dirty_files, fail, hook_input, load_project, main, main_root, read, read_meta, run as shell, setup_root, take_option, write

USAGE = "usage: python -m tools.agent_report <file> [--keep <path> ...] [--agent <name>] [--worktree <path>] | background | stop | selftest"
REPORTS = "reports"
# the line that the tool prints after a save; the stop hook finds it in the transcript of the subagent
SAVED = "agent report saved: "
# the first line of a saved report that names the files that the caller commits
KEPT = "uncommitted for the caller: "


def agents():
    """The names of the agent definitions of the setup."""
    return {path.stem for path in (ROOT / ".agents" / "agents").glob("*.md")}


def temporary_only(meta):
    """Whether an agent definition lets its agent write only in the temporary folders, which git ignores. Such an
    agent cannot clear an uncommitted change, so the gate skips that check for it."""
    allowed = meta.get("edit_allow")
    return isinstance(allowed, list) and bool(allowed) and all(glob.endswith("tmp/**") for glob in allowed)


def temporary_agents():
    """The names of the agent definitions that write only in the temporary folders."""
    folder = ROOT / ".agents" / "agents"
    return {path.stem for path in folder.glob("*.md") if temporary_only(read_meta(read(path), f".agents/agents/{path.name}"))}


def active_runs(root, builds=None):
    """One line per active build or test run of the worktree `root`: a detached run of a tool, the run lock of the test
    tool and a build or bake process in that worktree."""
    from tools import test

    code, output = shell(["git", "rev-parse", "--absolute-git-dir"], cwd=root)
    if code != 0:
        fail(f"{root} is no worktree of the repository: {output.strip()}")
    folder = Path(output.strip())
    lines = []
    for run_folder in sorted(folder.glob("setup-*-run")):
        holder = test.lock_state(run_folder / "run.txt", set())
        if holder and not (run_folder / "exit.txt").exists():
            tool = run_folder.name[len("setup-") : -len("-run")]
            lines.append(f"a run of python -m tools.{tool} is active, {holder}; call python -m tools.{tool} wait")
    holder = test.lock_state(folder / test.RUN_LOCK, set())
    if holder:
        lines.append(f"a test run is active, {holder}")
    place = f" in {Path(root).resolve().as_posix()} ("
    for line in test.busy_processes() if builds is None else builds:
        if place in line:
            lines.append(f"a build is active: {line}")
    return lines


def refusals(root, keep=(), builds=None, dirty=True):
    """The reasons why an agent of the worktree `root` cannot end its task yet. A kept path is a file or a folder that
    the caller commits. Without `dirty`, uncommitted changes of the worktree do not count."""

    def kept(name):
        name = name.rstrip("/")
        return any(name == path or name.startswith(path + "/") for path in (item.rstrip("/") for item in keep))

    lines = active_runs(root, builds)
    changed = [name for name in dirty_files(cwd=root) if not kept(name)] if dirty else []
    if changed:
        lines.append("the worktree holds uncommitted changes, commit them: " + ", ".join(changed))
    return lines


def kept_names(root, names):
    found = []
    for name in names:
        path = Path(name) if Path(name).is_absolute() else Path(root) / name
        try:
            found.append(path.resolve().relative_to(Path(root).resolve()).as_posix())
        except ValueError:
            fail(f"{name} lies outside the worktree {root}")
    return found


def report_folder():
    plan = active_plan()
    folder = plan["dir"] / "tmp" if plan else main_root() / "docs" / "milestones" / "tmp"
    return folder / REPORTS


def save(args):
    keep = []
    while "--keep" in args:
        keep.append(take_option(args, "--keep"))
    agent = take_option(args, "--agent")
    worktree = take_option(args, "--worktree")
    if len(args) != 1 or args[0].startswith("-"):
        fail(USAGE)
    source = Path(args[0]) if Path(args[0]).is_absolute() else Path.cwd() / args[0]
    if not source.is_file():
        fail(f"the report {args[0]} is no file")
    if worktree is not None:
        from tools import test

        root, _ = test.worktree_target(worktree)
        if root != ROOT.resolve():
            options = [item for path in keep for item in ("--keep", path)] + (["--agent", agent] if agent else [])
            return subprocess.run([sys.executable, "-m", "tools.agent_report", str(source.resolve()), *options], cwd=root).returncode
    if agent is not None and agent not in agents():
        fail(f"{agent} is no agent definition of .agents/agents/")
    keep = kept_names(ROOT, keep)
    own = kept_names(ROOT, [str(source)]) if setup_root(source) == ROOT.resolve() else []
    found = refusals(ROOT, keep + own, dirty=agent not in temporary_agents())
    if found:
        fail("the agent task cannot end yet:\n" + "\n".join(f"- {line}" for line in found))
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    target = report_folder() / f"{stamp}-{source.stem}.md"
    text = read(source).strip() + "\n"
    write(target, (KEPT + " ".join(keep) + "\n" if keep else "") + text)
    print(SAVED + target.resolve().as_posix())
    print(text, end="")
    return 0


# the setup tools that build or run tests; `build_tools` adds the build tools of a project, `busy_programs` its programs
BUILD_TOOLS = ("test", "check", "check_package", "release", "perf")


def build_or_test(command, project):
    """Whether a shell command calls a setup tool of BUILD_TOOLS or of `build_tools`, or a program of `busy_programs`.
    An agent runs the tests through the test tool, so the runner of `test_command` needs no own match."""
    tools = [*BUILD_TOOLS, *(re.escape(name) for name in project.get("build_tools", []))]
    if re.search(r"python3?(?:\.exe)?\s+-m\s+tools\.(?:" + "|".join(tools) + r")(?=\s|$|[;&|)])", command):
        return True
    programs = [rule.get("program", "") for rule in project.get("busy_programs", [])]
    return any(re.search(rf"(?:^|[\s;&|(/\\]){re.escape(name)}(?:\.exe)?(?=\s|$|[;&|)])", command) for name in programs if name)


def background_refusal(data, names, project=None):
    """The refusal of a build or test call of a setup agent that runs in the background, or None."""
    agent = data.get("agent_type")
    values = data.get("tool_input") or {}
    if agent not in names or not values.get("run_in_background"):
        return None
    if not build_or_test(values.get("command", ""), load_project() if project is None else project):
        return None
    return (
        f"The agent {agent} runs each build and each test in the foreground with the longest timeout of the shell tool."
        " When a tool prints still running, call its wait mode until it prints the result"
    )


def saved_report(transcript):
    """The path of the last report that the tool saved in the transcript of a subagent, or None."""
    found = None

    def scan(value):
        nonlocal found
        if isinstance(value, str):
            for line in value.splitlines():
                if line.startswith(SAVED):
                    found = line[len(SAVED) :].strip()
        elif isinstance(value, dict):
            for item in value.values():
                scan(item)
        elif isinstance(value, list):
            for item in value:
                scan(item)

    try:
        lines = Path(transcript).read_text(encoding="utf-8", errors="replace").splitlines()
    except (OSError, TypeError):
        return None
    for line in lines:
        try:
            scan(json.loads(line))
        except json.JSONDecodeError:
            continue
    return found


def stop_refusal(data, names, builds=None, root_of=setup_root, temporary=None):
    """The refusal of the stop of a setup agent: it saved no report, or its worktree has an active run or an uncommitted
    change. An uncommitted change does not count for an agent of `temporary`, which writes only in the temporary
    folders. A stop that a stop hook already held once passes, so the hook never holds a subagent forever."""
    if data.get("agent_type") not in names or data.get("stop_hook_active"):
        return None
    report = saved_report(data.get("agent_transcript_path"))
    ending = "End the task with python -m tools.agent_report <file> in the worktree of the task"
    if not report or not Path(report).is_file():
        return f"The agent {data['agent_type']} saved no report. {ending}"
    root = root_of(report)
    if root is None:
        return f"The report {report} lies outside the repository. {ending}"
    first = read(report).split("\n", 1)[0]
    keep = first[len(KEPT) :].split() if first.startswith(KEPT) else []
    temporary = temporary_agents() if temporary is None else temporary
    found = refusals(root, keep, builds, dirty=data["agent_type"] not in temporary)
    if found:
        return "The agent task cannot end yet:\n" + "\n".join(f"- {line}" for line in found) + f"\n{ending}"
    return None


def hook(refusal):
    data = hook_input()
    message = refusal(data, agents())
    if message:
        print(message, file=sys.stderr)
        return 2
    return 0


def selftest():
    errors, checks = [], 0
    names = {"implementor", "reviewer"}
    project = {"busy_programs": [{"program": "make", "label": "build"}], "test_command": "python -m runner {names}"}

    def call(command, agent="implementor", background=True):
        return {"agent_type": agent, "tool_input": {"command": command, "run_in_background": background}}

    cases = [
        ("a background test run of an agent", call("python -m tools.test sample"), True),
        ("a background check of an agent", call("cd /w && python -m tools.check"), True),
        ("a background build of a bound program", call("make app"), True),
        ("a background build by its path", call("/usr/bin/make app"), True),
        ("a background call of another command", call("python -m tools.timing report"), False),
        ("a background server of an agent", call("python serve.py"), False),
        ("a foreground test run of an agent", call("python -m tools.test sample", background=False), False),
        ("a background test run of the main session", {"tool_input": {"command": "python -m tools.test", "run_in_background": True}}, False),
        ("a background test run of another agent", call("python -m tools.test", agent="other"), False),
    ]
    for title, data, refused in cases:
        checks += 1
        found = background_refusal(data, names, project)
        if (found is not None) != refused:
            errors.append(f"{title}: {found}")
    wrapper = call("python -m tools.wrapper build")
    checks += 2
    if background_refusal(wrapper, names, {**project, "build_tools": ["wrapper"]}) is None:
        errors.append("a background call of a build tool of build_tools must refuse")
    if background_refusal(wrapper, names, project) is not None:
        errors.append("a background call of a tool outside build_tools must pass")
    checks += 3
    if not temporary_only({"edit_allow": ["docs/plans/*/tmp/**", "docs/milestones/*tmp/**"]}):
        errors.append("an agent that writes only in the temporary folders must skip the dirty check")
    if temporary_only({}) or temporary_only({"edit_allow": ["docs/research/**", "docs/plans/*/tmp/research/**"]}):
        errors.append("an agent that writes outside the temporary folders must keep the dirty check")
    worktree = (main_root() / ".worktrees" / "sample").as_posix()
    command = f"python -m tools.agent_report --worktree {worktree} {worktree}/docs/plans/sample/tmp/report.md --agent reviewer"
    from tools import agent_guard

    if agent_guard.bash_refusal("reviewer", command) is not None:
        errors.append(f"the guard of the reviewer must allow the report with --worktree: {agent_guard.bash_refusal('reviewer', command)}")
    for path in (str(ROOT / "docs"), str(main_root().parent)):
        checks += 1
        try:
            save([str(Path(__file__)), "--worktree", path])
            errors.append(f"--worktree {path} must fail")
        except Fail:
            pass
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder).resolve() / "work"
        root.mkdir()
        for command in (["init", "-q"], ["config", "user.email", "s@example.com"], ["config", "user.name", "s"]):
            subprocess.run(["git", *command], cwd=root, check=True)
        write(root / "a.txt", "a\n")
        subprocess.run(["git", "add", "a.txt"], cwd=root, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "a"], cwd=root, check=True)
        build = f"1 build in {root.as_posix()} (make app)"
        checks += 4
        if refusals(root, builds=[]):
            errors.append(f"a clean worktree: {refusals(root, builds=[])}")
        if not any("build is active" in line for line in refusals(root, builds=[build])):
            errors.append("an active build must refuse")
        write(root / "a.txt", "b\n")
        if not any("uncommitted" in line for line in refusals(root, builds=[])):
            errors.append("a dirty worktree must refuse")
        if refusals(root, keep=["a.txt"], builds=[]):
            errors.append("a kept file must pass")
        checks += 2
        if refusals(root, builds=[], dirty=False):
            errors.append("a dirty worktree must pass for an agent that writes only in the temporary folders")
        if not refusals(root, builds=[build], dirty=False):
            errors.append("an active build must refuse also for an agent that writes only in the temporary folders")
        write(root / "draft" / "b.txt", "b\n")
        checks += 1
        if refusals(root, keep=["a.txt", "draft/"], builds=[]):
            errors.append("a kept folder must pass")
        (root / "draft" / "b.txt").unlink()
        subprocess.run(["git", "checkout", "-q", "--", "a.txt"], cwd=root, check=True)
        git_folder = Path(subprocess.run(["git", "rev-parse", "--absolute-git-dir"], cwd=root, capture_output=True, text=True).stdout.strip())
        other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        try:
            from tools import test

            write(git_folder / "setup-test-run" / "run.txt", f"{test.process_key(other.pid)}\npython -m tools.test\n")
            checks += 2
            if not any("python -m tools.test wait" in line for line in refusals(root, builds=[])):
                errors.append("an active detached run must refuse")
            write(git_folder / "setup-test-run" / "exit.txt", "0\n")
            if refusals(root, builds=[]):
                errors.append(f"an ended detached run must pass: {refusals(root, builds=[])}")
        finally:
            other.kill()
            other.wait()
        transcript = root.parent / "transcript.jsonl"
        report = root.parent / "report.md"
        write(report, "done\n")
        stop = {"agent_type": "implementor", "agent_transcript_path": str(transcript)}
        write(transcript, json.dumps({"message": {"content": [{"type": "text", "text": "no report"}]}}) + "\n")
        checks += 4
        if not stop_refusal(stop, names, builds=[]):
            errors.append("a stop without a report must refuse")
        if stop_refusal({**stop, "stop_hook_active": True}, names, builds=[]):
            errors.append("a stop that a hook held once must pass")
        line = {"message": {"content": [{"type": "tool_result", "content": SAVED + report.as_posix() + "\ndone"}]}}
        write(transcript, json.dumps(line) + "\n")
        found = stop_refusal(stop, names, builds=[])
        if found is None or "outside the repository" not in found:
            errors.append(f"a report outside the repository must refuse: {found}")
        if stop_refusal({**stop, "agent_type": "other"}, names, builds=[]):
            errors.append("the stop of another agent must pass")
        checks += 2
        found = stop_refusal(stop, names, builds=[], root_of=lambda path: root)
        if found:
            errors.append(f"a stop after a saved report in a clean worktree must pass: {found}")
        write(root / "a.txt", "c\n")
        found = stop_refusal(stop, names, builds=[], root_of=lambda path: root, temporary=set())
        if found is None or "uncommitted" not in found:
            errors.append(f"a stop with an uncommitted change after the report must refuse: {found}")
        checks += 1
        found = stop_refusal({**stop, "agent_type": "reviewer"}, names, builds=[], root_of=lambda path: root, temporary={"reviewer"})
        if found:
            errors.append(f"the stop of an agent that writes only in the temporary folders must pass a dirty worktree: {found}")
    if errors:
        fail("agent_report selftest failed:\n" + "\n".join(errors))
    print(f"agent_report selftest passed: {checks} checks")
    return 0


def run(args):
    if args == ["selftest"]:
        return selftest()
    if args == ["background"]:
        return hook(background_refusal)
    if args == ["stop"]:
        return hook(stop_refusal)
    if not args:
        fail(USAGE)
    return save(list(args))


if __name__ == "__main__":
    main(run)
