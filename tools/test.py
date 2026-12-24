import atexit
import datetime
import fnmatch
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ElementTree
from collections import Counter
from pathlib import Path
from urllib.parse import unquote

from tools._lib import (
    LOG_FOLDER,
    MANUAL_RECORDS,
    ON_DEMAND_RECORDS,
    PROJECT_FILE,
    ROOT,
    RUN_RECORDS,
    RUN_SUBJECT,
    SUITE_TESTS,
    Fail,
    Problems,
    active_plan,
    any_match,
    branch,
    build_env,
    clean_tree,
    command_table,
    commit,
    common_dir,
    earlier_pass,
    fail,
    git,
    git_dir,
    in_worktree,
    input_changes,
    input_errors,
    load_project,
    main,
    main_root,
    milestone_logs,
    parse_check,
    pass_changes,
    pass_files,
    product_changes,
    progress_row,
    read,
    require_plan,
    run as shell,
    section,
    setup_root,
    take_option,
    unclean,
    write,
)

# the lines of output that the tool prints per failed test, and for a failed run without a report file
FAILURE_LINES = 60
# the graphics slots lie in this folder of the shared Git folder; `graphics_slots` of the bindings overrides the count
GRAPHICS_FOLDER = "setup-graphics"
GRAPHICS_SLOTS = 2
# the seconds between two looks for a free graphics slot
SLOT_POLL = 10


def evidence_path(plan, step_id):
    return plan["dir"] / "evidence" / f"{step_id}-test.txt"


def append_evidence(plan, step_id, name, command, code, output, extra=(), head=None):
    """Appends one run to the evidence of a step. `extra` holds further header lines, for example of a run that must
    fail. `head` is the commit of the run when the caller read it before the run."""
    path = evidence_path(plan, step_id)
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    lines = "".join(f"{line}\n" for line in extra)
    block = (
        f"=== run\nname: {name}\ncommand: {command}\nhead: {head or git('rev-parse', '--short=12', 'HEAD')}\n{lines}"
        f"exit: {code}\ndate: {stamp}\noutput:\n{output.rstrip()}\n=== end\n"
    )
    # the step tool commits the evidence with the review start and with the step close
    write(path, (read(path) if path.exists() else "") + block)


COMMITTED_LINE = "tree: committed"
UNCHANGED = "only records of the tools changed since"


def evidence_runs(plan, step_id, full=False):
    """The runs of the evidence file as dicts with the test name, the exit code, whether the run had to fail and
    whether it counts. A run of several tests gives one entry per test. With `full`, each entry also holds the commit
    of the run and whether the run saw no uncommitted file that ends a pass."""
    path = evidence_path(plan, step_id)
    runs = []
    run = None
    for line in read(path).split("\n") if path.exists() else []:
        if line == "=== run":
            run = {"names": None, "expect": "pass", "counts": True}
        elif line == "output:" and run:
            more = {"head": run.get("head", ""), "committed": run.get("committed", False)} if full else {}
            runs += [{"name": name, "code": run["code"], "expect": run["expect"], "counts": run["counts"], **more} for name in run["names"] or [] if "code" in run]
            run = None
        elif run is not None and line.startswith("name: "):
            run["names"] = line[6:].split()
        elif run is not None and line.startswith("names: "):
            run["names"] = json.loads(line[7:])
        elif run is not None and line.startswith("exit: "):
            run["code"] = int(line[6:])
        elif run is not None and line.startswith("expect: "):
            run["expect"] = line[8:]
        elif run is not None and line == "counts: no":
            run["counts"] = False
        elif run is not None and line.startswith("head: "):
            run["head"] = line[6:]
        elif run is not None and line == COMMITTED_LINE:
            run["committed"] = True
    return runs


def run_lines(names, seconds, committed):
    """The header lines of a run in the evidence: names with a space, the run time, and the mark of a run on a tree
    without an uncommitted file that ends a pass."""
    spaced = [f"names: {json.dumps(names)}"] if any(" " in item for item in names) else []
    return [*spaced, f"seconds: {seconds:.1f}", *([COMMITTED_LINE] if committed else [])]


def evidence_pass(plan, step_id, check_type, names, changed=()):
    """The note of the evidence that the step close accepts in place of a run, or None. Each test or command of the
    gate needs a passed run as its newest run that had to pass, on a tree without an uncommitted file of `pass_files`, and
    no such file changed since the commit of that run."""
    runs = [run for run in evidence_runs(plan, step_id, True) if run["expect"] == "pass"]
    if not any(run["code"] == 0 and run["committed"] for run in runs):
        return None
    names = list(names)
    if check_type == "TEST":
        names += select_tests(load_project(), names, False, False, changed)[0][len(names):]
    heads = []
    for name in names:
        last = next((run for run in reversed(runs) if run["name"] == name), None)
        if not last or last["code"] != 0 or not last["committed"] or not git("rev-parse", "--verify", "--quiet", f"{last['head']}^{{commit}}", check=False):
            return None
        if pass_changes(last["head"]):
            return None
        heads.append(last["head"])
    if not heads:
        return None
    return f"accepted the evidence of the passed run of {', '.join(names)} at {' '.join(dict.fromkeys(heads))}: {UNCHANGED}"


def failed_before_passed(plan, step_id, name):
    """Whether the evidence of a step shows a counted run of the test `name` that had to fail and failed, before a
    passing run, as a bug fix needs it."""
    runs = [run for run in evidence_runs(plan, step_id) if run["name"] == name]
    failed = next((index for index, run in enumerate(runs) if run["expect"] == "fail" and run["counts"] and run["code"] != 0), None)
    return failed is not None and any(run["expect"] == "pass" and run["code"] == 0 for run in runs[failed + 1 :])


# the types of a check that run as a run that must fail, so a bug step shows its failing run of such an acceptance
MUST_FAIL_TYPES = ("TEST", "COMMAND")


def failing_run_error(plan, step_id, check_type, name):
    """The error of a bug step whose evidence shows no failing run of its check before a passing run, or None."""
    if check_type not in MUST_FAIL_TYPES or failed_before_passed(plan, step_id, name):
        return None
    return (
        f"the evidence of {step_id} must show a failing run of {name} before a passing run:"
        f" run python -m tools.test {name} --step {step_id} --fails on the code before the fix"
    )


SPIKE_BRANCH = re.compile(r"^spike/(M\d{3}-P\d{3})-R\d{2}$")


def spike_logs(name, home):
    """The log folder of the plan that owns the spike branch `name`, in the worktree of that plan under the main
    repository `home`. None for another branch or a plan without a worktree."""
    match = SPIKE_BRANCH.match(name or "")
    if not match:
        return None
    plan_id = match.group(1)
    folders = sorted(path for path in (home / ".worktrees" / plan_id / "docs" / "plans").glob(f"{plan_id}-*") if path.is_dir())
    return folders[0] / "tmp" / LOG_FOLDER if folders else None


def log_path(plan=None):
    """A new log file: in the temporary folder of the plan of this worktree or of the plan that owns this spike, else
    in that of the milestones."""
    plan = plan or (active_plan() if in_worktree() else None)
    if plan and in_worktree():
        folder = plan["dir"] / "tmp" / LOG_FOLDER
    else:
        folder = (spike_logs(branch(), main_root()) if in_worktree() else None) or milestone_logs()
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    return folder / f"{stamp}.log"


RUN_LOCK = "setup-test-run.lock"


def process_key(pid):
    """The id and the start time of a live process, which tell it from a later process with the same id. None for a
    process that ended."""
    import psutil

    try:
        return f"{pid} {psutil.Process(pid).create_time():.3f}"
    except psutil.NoSuchProcess:
        return None


def lock_state(path, own):
    """`own` when a process of the set `own` holds the lock file `path`, the line of another live holder, or None for a
    missing lock or one whose process ended."""
    try:
        key, _, about = read(path).partition("\n")
    except FileNotFoundError:
        return None
    pid = key.split()[0] if key.split() else ""
    if not pid.isdigit() or process_key(int(pid)) != key:
        return None
    return "own" if int(pid) in own else f"process {pid}: {about.strip()}"


def release(path):
    if lock_state(path, {os.getpid()}) == "own":
        os.remove(path)


def claim(path, about):
    """Takes the lock file `path` for this process until its end. Returns None when this process or one of its parents
    holds the lock, else the line of the live process that holds it. A lock of an ended process goes."""
    import psutil

    me = psutil.Process()
    own = {me.pid} | {process.pid for process in me.parents()}
    temp = path.with_name(f"{path.name}.{me.pid}")
    write(temp, f"{process_key(me.pid)}\n{about}\n")
    try:
        for _ in range(3):
            try:
                os.link(temp, path)
            except FileExistsError:
                state = lock_state(path, own)
                if state:
                    return None if state == "own" else state
                try:
                    os.remove(path)
                except FileNotFoundError:
                    pass
                continue
            atexit.register(release, path)
            return None
    finally:
        os.remove(temp)
    return lock_state(path, own) or "a run that takes the lock at the same time"


def hold_run():
    """Takes the run lock of this worktree. Fails while the tool of another run lives, before it ends a process."""
    tool_name = Path(sys.argv[0]).stem
    holder = claim(git_dir() / RUN_LOCK, f"python -m tools.{tool_name} {' '.join(sys.argv[1:])}".strip())
    if holder:
        fail(f"another test run of this worktree still runs, {holder}\nwait for its end and run again; this run ended no process")


def end_tree(pid):
    """Ends a process and each process that it started."""
    import psutil

    try:
        parent = psutil.Process(pid)
        tree = parent.children(recursive=True) + [parent]
    except psutil.NoSuchProcess:
        return
    for process in tree:
        try:
            process.kill()
        except psutil.NoSuchProcess:
            pass
    psutil.wait_procs(tree, timeout=10)


def run_limited(command, limit, env=None):
    """Runs a command line with a time limit in seconds. On the limit and on each early stop it ends the whole process
    tree. Returns the exit code, the output and whether the run hung."""
    try:
        process = subprocess.Popen(command, cwd=ROOT, shell=isinstance(command, str), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    except OSError as error:
        return 127, f"{error}. Report missing requirements for project-update.", False
    hung = False
    try:
        output, _ = process.communicate(timeout=limit)
    except subprocess.TimeoutExpired:
        hung = True
        end_tree(process.pid)
        output, _ = process.communicate()
    except BaseException:
        end_tree(process.pid)
        raise
    text = output.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
    if process.returncode in (127, 9009):
        text += "\nCommand unavailable? Check PATH and report missing requirements for project-update.\n"
    return (process.returncode or 1) if hung else process.returncode, text, hung


def end_leftovers(patterns):
    """Ends the test processes of this repository that still run, for example after a run whose tool was stopped.
    A test process runs an executable that matches a glob of `test_binaries`. Returns one line per ended process."""
    import psutil

    if not patterns:
        return []
    lines = []
    root = Path(ROOT).resolve()
    for process in psutil.process_iter(["pid", "exe"]):
        exe = process.info.get("exe")
        if not exe or process.pid == os.getpid():
            continue
        try:
            name = Path(exe).resolve().relative_to(root).as_posix()
        except ValueError:
            continue
        if any_match(name, patterns):
            end_tree(process.pid)
            lines.append(f"ended the leftover test process {process.pid} {name}")
    return lines


def worktree_roots():
    lines = git("worktree", "list", "--porcelain").splitlines()
    return [Path(line[len("worktree ") :]).resolve() for line in lines if line.startswith("worktree ")]


def busy_lines(processes, roots, patterns, own):
    lines = []
    for pid, exe in processes:
        if not exe or pid in own:
            continue
        path = Path(exe).resolve()
        for root in roots:
            try:
                name = path.relative_to(root).as_posix()
            except ValueError:
                continue
            if any_match(name, patterns):
                lines.append(f"{pid} {path.as_posix()}")
                break
    return lines


def busy_rule(name, cmdline, rules):
    """The rule of `busy_programs` that matches a process: its program stem and, when the rule names flags, one of them."""
    stem = Path(name or "").stem.lower()
    for rule in rules:
        flags = set(rule.get("flags", []))
        if stem == rule["program"].lower() and (not flags or flags & set(cmdline or [])):
            return rule
    return None


def build_lines(processes, roots, own, rules):
    lines, seen = [], set()
    for pid, name, cwd, cmdline, environ in processes:
        rule = busy_rule(name, cmdline, rules)
        if not rule or pid in own:
            continue
        label = rule["label"]
        folder = (environ or {}).get(rule.get("root_variable", "")) or cwd
        if not folder:
            continue
        path = Path(folder).resolve()
        holders = [root for root in roots if path == root or root in path.parents]
        place = "in " + max(holders, key=lambda root: len(root.parts)).as_posix() if holders else "outside the worktrees"
        if (label, place) in seen:
            continue
        seen.add((label, place))
        command = " ".join([Path(cmdline[0]).stem, *cmdline[1:]]) if cmdline else name
        lines.append(f"{pid} {label} {place} ({command[:160]})")
    return lines


def busy_processes(extra=()):
    import psutil

    me = psutil.Process()
    own = {me.pid} | {process.pid for process in me.parents() + me.children(recursive=True)}
    project = load_project()
    rules = project.get("busy_programs", [])
    tests, builds = [], []
    for process in psutil.process_iter(["pid", "exe", "name", "cwd", "cmdline"]):
        info = process.info
        tests.append((process.pid, info.get("exe")))
        environ = None
        rule = busy_rule(info.get("name"), info.get("cmdline"), rules)
        if rule and rule.get("root_variable"):
            try:
                environ = process.environ()
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
        builds.append((process.pid, info.get("name"), info.get("cwd"), info.get("cmdline"), environ))
    roots = worktree_roots()
    return busy_lines(tests, roots, [*project.get("test_binaries", []), *extra], own) + build_lines(builds, roots, own, rules)


def on_demand(project=None):
    return set((project or load_project()).get("on_demand", []))


def qualified_names(names, name):
    return [full for full in names if full.endswith((" " + name, ":" + name, "/" + name, "." + name))]


def demand_target(check_type, name, project=None):
    if check_type not in ("TEST", "COMMAND"):
        return None
    project = project or load_project()
    own = on_demand(project)
    if check_type == "TEST" and name not in own and project.get("test_list") and qualified_names(own, name):
        selected, _ = select_tests(project, [name], False, False)
        name = selected[0]
    return name if name in own else None


def skip_line(check_type, name):
    return f'skipped the on-demand check {name}: it runs alone with python -m tools.test "{check_type} {name} passes" --step <step>'


def demand_split(project, check_type, names, targets=None):
    own = on_demand(project)
    pairs = list(zip(names, targets or names))
    return [name for name, target in pairs if target not in own], [skip_line(check_type, target) for _, target in pairs if target in own]


def declared_inputs(name):
    return name in load_project().get("on_demand_inputs", {})


def recorded_pass(all_problems, name):
    record, changed = earlier_pass(all_problems, name, ON_DEMAND_RECORDS)
    if record and not changed:
        return True, f"the on-demand pass at {record['ids'][-1]} holds, no {'input' if declared_inputs(name) else 'product'} file changed since"
    stale = f", the pass at {record['ids'][-1]} no longer holds, these files changed since: {' '.join(changed)}" if record else ""
    return False, f"the on-demand check {name} has no current pass{stale}"


def record_on_demand(problems, item, name, passed, head):
    changed = product_changes("HEAD", name) if passed else []
    if changed:
        return f"no pass recorded for {name}: commit these {'input' if declared_inputs(name) else 'product'} files first, then run it again: {' '.join(changed)}"
    problems.record(ON_DEMAND_RECORDS[0] if passed else ON_DEMAND_RECORDS[1], item, name, head)
    return f"recorded on demand {'passed' if passed else 'failed'} {item} {name} {head}"


# the name of the whole suite in its record
SUITE = "suite"


def suite_tests(problems):
    return problems.path.parent / "evidence" / SUITE_TESTS


def commit_records(problems, plan_id):
    """Saves the problems of a plan and commits its run records: the problems file and the test names of the suite pass."""
    problems.save()
    commit(RUN_SUBJECT + plan_id, [path for path in (problems.path, suite_tests(problems)) if path.exists()], verify=False)


def tree_state():
    """The head commit, and whether the work tree holds no uncommitted file that ends a recorded pass."""
    return git("rev-parse", "--short=12", "HEAD"), not pass_changes("HEAD")


def record_run(problems, item, check_type, name, passed, start, ran=()):
    """Records the result of a run of the whole suite or of a command in the problems of a plan, and returns the line
    for the output. `start` is the tree state before the run. A pass counts only when the tree held no uncommitted
    file of `pass_files` before and after the run and the head stayed. A failure is recorded only against an earlier pass,
    which it ends. A suite pass writes the names `ran` of its tests beside the evidence of the plan."""
    types, target = RUN_RECORDS[check_type], name if check_type == "COMMAND" else SUITE
    head, committed = start
    if not passed:
        if not earlier_pass([problems], target, types)[0]:
            return None
        problems.record(types[1], item, target, head)
        return f"recorded {types[1]} {item} {target} {head}"
    if not committed or tree_state() != start:
        return f"no pass recorded for {target}: the run saw a new commit or an uncommitted file that is no record of a tool"
    problems.record(types[0], item, target, head)
    if check_type == "SUITE":
        write(suite_tests(problems), f"head: {head}\n" + "".join(f"{case}\n" for case in sorted(ran)))
    return f"recorded {types[0]} {item} {target} {head}"


def passed_tests(problems, head):
    """The names of the tests that the recorded suite pass at the commit `head` ran. Empty when the file of the names
    belongs to another pass or the runner wrote no test report."""
    path = suite_tests(problems)
    lines = read(path).split("\n") if path.is_file() else []
    return [line for line in lines[1:] if line.strip()] if lines[:1] == [f"head: {head}"] else []


def accepted_tests(problems):
    """The names of the tests of the suite pass that the gates accept now."""
    record, changed = earlier_pass([problems], SUITE, RUN_RECORDS["SUITE"])
    return passed_tests(problems, record["ids"][-1]) if record and not changed else []


def accepted_pass(problems, check_type, name=""):
    """The note of the recorded pass that a gate accepts in place of a run, or None. The pass of the whole suite or
    of a command holds while only records of the tools changed since its commit. A test holds through such a suite pass only when
    the names of that pass show that the test ran, so a runner without a test report runs the test."""
    if check_type not in ("SUITE", "TEST", "COMMAND"):
        return None
    run_type = "COMMAND" if check_type == "COMMAND" else "SUITE"
    record, changed = earlier_pass([problems], name if run_type == "COMMAND" else SUITE, RUN_RECORDS[run_type])
    if not record or changed:
        return None
    head = record["ids"][-1]
    if check_type == "TEST":
        if not any(case == name or matches(case, name) for case in passed_tests(problems, head)):
            return None
        return f"accepted the test {name} from the suite pass at {head}: it ran and passed there, and {UNCHANGED}"
    return f"accepted the pass of {'the command ' + name if run_type == 'COMMAND' else 'the whole suite'} at {head}: {UNCHANGED}"


def on_demand_check(all_problems, problems, item, name, check_type="COMMAND"):
    passed, note = recorded_pass(all_problems, name)
    if passed:
        return True, note
    head = git("rev-parse", "--short=12", "HEAD")
    code, text = execute(check_type, name, demand=True)
    return code == 0, f"{text}\n{record_on_demand(problems, item, name, code == 0, head)}"


def demand_errors(all_problems, names, command):
    errors = []
    for name in names:
        passed, note = recorded_pass(all_problems, name)
        if not passed:
            errors.append(f"{note}: run {command} {name}")
    return errors


def report_cases(path):
    cases = []
    root = ElementTree.parse(path).getroot()
    if root.tag not in ("testsuite", "testsuites", "testcase"):
        return [("the run", "error", "invalid JUnit report")]
    for case in root.iter("testcase"):
        name = " ".join(part for part in (case.get("classname"), case.get("name")) if part)
        states = {case.get(key, "").lower() for key in ("status", "result")}
        if case.find("error") is not None or "error" in states:
            state = "error"
        elif case.find("failure") is not None:
            state = "failed"
        elif case.find("skipped") is not None or states & {"notrun", "skipped", "disabled", "suppressed", "ignored"}:
            state = "skipped"
        elif not case.get("name") or states - {"", "run", "passed", "pass", "success", "completed"}:
            state = "incomplete"
        else:
            state = "passed"
        failures = [child for child in case if child.tag in ("failure", "error")]
        parts = []
        for child in failures + [child for child in case if child.tag in ("system-out", "system-err")]:
            parts += [child.get("message") or "", child.text or ""]
        cases.append((name, state, "\n".join(part.strip("\n") for part in parts if part.strip())))
    for suite in root.iter():
        if suite.tag not in ("testsuite", "testsuites"):
            continue
        name = suite.get("name") or "the run"
        for child in suite:
            if child.tag in ("failure", "error"):
                cases.append((name, "error", child.get("message") or child.text or child.tag))
        for key, tag in (("errors", "error"), ("failures", "failure"), ("tests", "testcase")):
            value = suite.get(key, "0")
            if not value.isdecimal() or int(value) > sum(1 for _ in suite.iter(tag)):
                cases.append((name, "error", f"incomplete report: {key}={value}"))
    return cases


def tail(text, limit=FAILURE_LINES):
    lines = text.rstrip().split("\n")
    return "\n".join(lines[-limit:])


# a test runs this many times in all when it failed: the first run and the runs alone after it
RUNS = 4
# a run with more failed tests than this runs no test again: so many failures have a shared cause
RERUN_LIMIT = 5
# a run up to this many tests names each test in the output; a larger run names them in its log
LISTED = 30


def matches(case, name, contains=False):
    """Whether a test case has the name: one whole part of its name, or any part of it with `contains`."""
    if contains:
        return name in case
    return re.search(rf"(?:^|[\s:./]){re.escape(name)}(?:$|[\s:./])", case) is not None


def read_cases(report, required=False):
    if not report:
        return None
    try:
        return report_cases(ROOT / report)
    except FileNotFoundError:
        return [("the run", "error", f"missing report {report}")] if required else None
    except (ElementTree.ParseError, OSError) as error:
        return [("the run", "error", f"invalid report {report}: {error}")]


def test_commands(project, names, exact=False):
    own = project.get("feature_tests", {})
    shared = [name for name in names if name not in own]
    template = project["test_command"]
    if not shared:
        commands = []
    elif exact or any(not re.fullmatch(r"[\w:./-]+", item) for item in shared):
        try:
            lexer = shlex.shlex(template, posix=True)
            lexer.whitespace_split = True
            lexer.commenters = ""
            if os.name == "nt":
                lexer.escape = ""
            words = list(lexer)
        except ValueError as error:
            fail(f"invalid test_command: {error}")
        if "{names}" in words:
            commands = [[arg for word in words for arg in (shared if word == "{names}" else [word])]]
        elif any("{name}" in word for word in words):
            commands = [[word.replace("{name}", item) for word in words] for item in shared]
        else:
            fail("test_command needs {name} or a separate {names} argument for literal test names")
    elif "{names}" in template:
        commands = [template.replace("{names}", " ".join(shared))]
    else:
        commands = [template.replace("{name}", item) for item in shared]
    groups = [shared] if "{names}" in template else [[name] for name in shared]
    return list(zip(commands, groups)) + [(own[name], [name]) for name in names if name in own]


def suite_commands(project):
    own = on_demand(project)
    return [project["test_suite"], *(command for name, command in project.get("feature_tests", {}).items() if name not in own)]


def uses_graphics(project, names):
    """Whether a run of the tests or commands `names` uses the graphics card: a name matches a glob of
    `graphics_tests` in the bindings and no glob of it with a leading `!`."""
    globs = project.get("graphics_tests", [])
    taken = [glob for glob in globs if not glob.startswith("!")]
    left = [glob[1:] for glob in globs if glob.startswith("!")]

    def matched(name, patterns):
        return any(fnmatch.fnmatchcase(name, pattern) for pattern in patterns)

    return any(matched(name, taken) and not matched(name, left) for name in names)


def graphics_slots(project):
    return project.get("graphics_slots", GRAPHICS_SLOTS)


def slot_paths(project, folder=None):
    folder = folder or common_dir() / GRAPHICS_FOLDER
    folder.mkdir(exist_ok=True)
    return [folder / f"slot-{number}.lock" for number in range(1, graphics_slots(project) + 1)]


def slot_holders(project):
    """The line of each live run of any worktree that holds a graphics slot."""
    return [state for state in (lock_state(path, set()) for path in slot_paths(project)) if state]


def take_slot(project, about, folder=None, poll=SLOT_POLL):
    """Waits for a free graphics slot and takes it. Returns the slot and the lines of the wait."""
    start, lines = time.monotonic(), []
    while True:
        holders = []
        for path in slot_paths(project, folder):
            holder = claim(path, about)
            if holder is None:
                if lines:
                    lines.append(f"took a graphics slot after {time.monotonic() - start:.0f} s")
                    print(lines[-1], flush=True)
                return path, lines
            holders.append(holder)
        if not lines:
            lines.append(f"waiting for a free graphics slot, all {len(holders)} are held:\n" + "\n".join(f"  {line}" for line in holders))
            print(lines[-1], flush=True)
        if time.monotonic() - start > project["test_run_limit"]:
            fail(f"no graphics slot came free in {project['test_run_limit']} seconds:\n" + "\n".join(holders))
        time.sleep(poll)


def run_once(command, project, plan, graphics=False, required=True):
    """One run of a command line with a fresh report, in a graphics slot for a run that uses the graphics card.
    Returns the exit code, the output, the log, the cases of the report or None, and whether the run hung."""
    report = project.get("test_report")
    if report and (ROOT / report).is_file():
        os.remove(ROOT / report)
    ended = end_leftovers(project.get("test_binaries", []))
    slot, waited = take_slot(project, f"{ROOT.resolve().as_posix()}: {command}") if graphics else (None, [])
    try:
        code, output, hung = run_limited(command, project["test_run_limit"], build_env(project))
    finally:
        if slot:
            release(slot)
    output = "".join(line + "\n" for line in ended + waited) + output
    log = log_path(plan)
    write(log, output)
    return code, output, log, read_cases(report, required), hung


def rerun(case, project, plan, exact=False):
    short = case if exact else re.split(r"[\s:./]+", case)[-1]
    command, _ = test_commands(project, [short], exact)[0]
    failed, logs = 0, []
    for _ in range(RUNS - 1):
        code, output, log, cases, hung = run_once(command, project, plan, uses_graphics(project, [short]))
        logs.append(str(log))
        completed = [(name, state) for name, state, _ in cases or [] if state != "skipped"]
        if hung or completed != [(case, "failed")] and (code or completed != [(case, "passed")]):
            return None, logs
        failed += completed[0][1] == "failed"
    return failed, logs


def summary(code, output, cases, names, log, project, plan, contains=False, hung=False, exact=False):
    """The short result of a run for the agent, the exit code and one line per failure for the end block. It names
    each test that ran. A failed test runs alone again, so the result tells a steady defect from a test without a fixed
    result. A hang is a failure."""
    if hung:
        limit = project["test_run_limit"]
        text = f"hang: the run reached the time limit of {limit} seconds and its processes were ended, full output: {log}\n{tail(output)}"
        return code, text, [f"- the run: hang at the time limit of {limit} seconds, log: {log}"]
    if cases is None:
        if code == 0:
            return 0, "passed", []
        return code, f"failed, full output: {log}\n{tail(output)}", [f"- the run: exit code {code} without a test report, log: {log}"]

    def selected(case, name):
        return case == name if exact else matches(case, name, contains)

    completed = [item for item in cases if item[1] in ("passed", "failed")]
    counted = [item for item in completed if not names or any(selected(item[0], name) for name in names)]
    extra = [case for case, state, _ in completed if names and not any(selected(case, name) for name in names)]
    skipped = [case for case, state, _ in cases if state == "skipped"]
    errors = [f"{case}: {state} {tail(message)}".rstrip() for case, state, message in cases if state in ("error", "incomplete")]
    failed = [(case, text) for case, state, text in counted if state == "failed"]
    ran = [case for case, _, _ in counted]
    for name in names:
        found = sum(selected(case, name) for case in ran)
        if not found:
            reason = "skipped" if any(selected(case, name) for case in skipped) else "missing or incomplete"
            errors.append(f"{name}: {reason}")
        elif exact and found > 1:
            errors.append(f"{name}: ambiguous result")
    listed = len(ran) <= LISTED and not any(", " in case for case in ran)
    lines = [f"ran {len(ran)}: {', '.join(ran)}" if listed else f"ran {len(ran)}, each named in {log}"]
    if not listed:
        write(log, read(log) + RAN_HEADING + "\n".join(ran) + "\n")
    if skipped:
        lines.append(f"skipped {len(skipped)}: {', '.join(skipped[:LISTED])}")
    if extra:
        lines.append(f"also ran, not counted: {', '.join(extra[:LISTED])}")
        if exact or any(state == "failed" and case in extra for case, state, _ in completed):
            errors.append("the runner executed unexpected checks")
    if not failed and not errors and code == 0:
        return 0, "\n".join([f"passed {len(ran)}"] + lines), []
    if code and not failed:
        errors.append(f"the run: exit code {code}")
        lines.append(tail(output))
    lines.insert(0, f"passed {len(ran) - len(failed)}, failed {len(failed)}, full output: {log}")
    lines += errors
    block = [f"- {error}, log: {log}" for error in errors]
    if len(failed) > RERUN_LIMIT:
        lines.append(f"{len(failed)} tests failed, so no test runs again: look for a shared cause")
    for case, text in failed:
        if errors or len(failed) > RERUN_LIMIT:
            lines += [f"--- failed: {case}, full output: {log}", tail(text)]
            block.append(f"- {case}: failed, not run again, log: {log}")
            continue
        count, logs = rerun(case, project, plan, exact or not names and bool(project.get("test_list")))
        if count is None:
            lines.append(f"--- incomplete rerun: {case}. Logs: {log} {' '.join(logs)}")
            block.append(f"- {case}: incomplete rerun, logs: {log} {' '.join(logs)}")
        elif count == RUNS - 1:
            lines.append(f"--- fails each time: {case}. A steady defect. Logs: {log} {' '.join(logs)}")
            block.append(f"- {case}: fails each time, logs: {log} {' '.join(logs)}")
        else:
            lines.append(
                f"--- fails in {count + 1} of {RUNS} runs: {case}. The test has no fixed result: the cause lies in the"
                f" timeline or the order of the test. Logs: {log} {' '.join(logs)}"
            )
            block.append(f"- {case}: fails in {count + 1} of {RUNS} runs, logs: {log} {' '.join(logs)}")
        lines.append(tail(text))
    return code or 1, "\n".join(lines), block


FAILED_HEADING = "failed tests:"
SUMMARY_PREFIX = "summary: "


def failure_block(entries):
    """The end block of a run: each failed test with its result of the runs alone and its logs."""
    return "\n".join([FAILED_HEADING, *entries])


def run_time(seconds):
    return f"run time {seconds:.0f} s"


def end_lines(text, block, seconds=None):
    """The last lines of a run: the summary line of `summary` again with the run time, then the block of the failed
    tests, so a caller reads both without a search in the log."""
    line = SUMMARY_PREFIX + text.split("\n", 1)[0] + ("" if seconds is None else f", {run_time(seconds)}")
    return "\n".join([line, *([failure_block(block)] if block else [])])


RAN_LINE = re.compile(r"^ran \d+: (.*)$")
RAN_LOG = re.compile(r"^ran \d+, each named in (.+)$")
RAN_HEADING = "\nTests that ran:\n"


def ran_names(text):
    """The names of the tests that ran, from the line `ran` of each result of `summary` in a text, or from the log
    that such a line names."""
    names = set()
    for line in text.split("\n"):
        listed, logged = RAN_LINE.match(line), RAN_LOG.match(line)
        if listed:
            names |= {name for name in listed.group(1).split(", ") if name.strip()}
        elif logged and Path(logged.group(1)).is_file():
            parts = read(Path(logged.group(1))).split(RAN_HEADING, 1)
            names |= {name for name in (parts[1] if len(parts) == 2 else "").split("\n") if name.strip()}
    return names


def existing_tests(project):
    """The names of the tests that exist, one per line of the command `test_list` of the binding. None without that
    command or when it fails."""
    command = project.get("test_list")
    if not command:
        return None
    try:
        result = subprocess.run(command, cwd=ROOT, shell=True, env=build_env(project), capture_output=True, timeout=project["test_run_limit"])
    except subprocess.TimeoutExpired:
        return None
    if result.returncode != 0:
        return None
    lines = result.stdout.decode("utf-8", errors="replace").splitlines()
    return Counter(line for line in lines if line.strip())


def count_text(ran, existing):
    """The line with the counts and the sorted names of the tests that did not run. Each test that ran exists."""
    if existing is None:
        return f"tests: {len(ran)} ran, the count of the tests that exist needs test_list in tools/project.toml", []
    total = set(existing) | ran
    return f"tests: {len(ran)} ran of {len(total)} that exist", sorted(total - ran)


def count_line(texts, plan=None, accepted=()):
    """The count of the tests that ran in the results `texts` next to the count of the tests that exist. A log names
    each test that did not run. `accepted` holds the names of the tests of an accepted suite pass."""
    line, missing = count_text(set(accepted).union(*(ran_names(text) for text in texts)), existing_tests(load_project()))
    if missing:
        log = log_path(plan)
        write(log, "Tests that did not run:\n" + "\n".join(missing) + "\n")
        line += f", {len(missing)} did not run, each named in {log}"
    return line


def writes_report(command, project):
    """Whether a command line calls the test runner of `test_command`, the words before its first option or name
    placeholder, so that a run of it writes the test report."""
    words = []
    for word in project.get("test_command", "").split():
        if word.startswith("--") or "{" in word:
            break
        words.append(word)
    return command != project.get("test_list") and bool(words and project.get("test_report")) and " ".join(words) in command


def fails_as_expected(cases, name, contains, code=None, exact=False):
    """Whether a run that must fail counts. A command without a test report counts by its exit code `code`. A test
    counts when the build passed, the test ran and it failed; a command with a test report, under the name None, when
    the build passed and a test of the report failed."""
    if code is not None:
        return (True, "failed as it must") if code != 0 else (False, "no failing run: the command passed")
    completed = [(case, state) for case, state, _ in cases or [] if state != "skipped"]
    if any(state in ("error", "incomplete") for _, state in completed):
        return False, "no failing run: runner error or incomplete report"
    found = [state for case, state in completed if name is None or (case == name if exact else matches(case, name, contains))]
    if not found:
        return False, "no failing run: the build failed or no test has the name"
    if exact and (len(found) != 1 or len(completed) != 1):
        return False, "no failing run: unexpected or ambiguous results"
    if "failed" not in found:
        return False, "no failing run: the test passed"
    return True, "failed as it must"


def execute(check_type, name="", plan=None, step_id=None, contains=False, must_fail=False, mutation=None, demand=False, review=False, changed=(), record=None):
    """Runs the suite, the named tests in one call of the runner, or a named command. `name` is one name or a list
    of test names. A run that must fail counts under the rules of `fails_as_expected`. An on-demand check runs
    only with `demand`, alone, and a run with `step_id` records its result. `record` holds the problems of a plan and
    an id: a run of the suite or of a command then records its result there under `record_run`, and the caller saves
    and commits it. Returns the exit code and the short result."""
    hold_run()
    project = load_project()
    names = [name] if isinstance(name, str) and name else list(name or [])
    own = on_demand(project)
    skipped = [skip_line("TEST", item) for item in project.get("feature_tests", {}) if item in own] if check_type == "SUITE" else []
    wanted, exact = select_tests(project, names, contains, review, changed) if check_type == "TEST" else ([], False)
    names.extend(wanted[len(names):])
    targets = [name if name in own else full for name, full in zip(names, wanted or names)]
    wanted_on_demand = [item for item in targets if item in own]
    if wanted_on_demand and not demand:
        names, skipped = demand_split(project, check_type, names, targets)
        wanted = [full for full, target in zip(wanted, targets) if target not in own]
        if not names:
            return 0, "\n".join(skipped)
    elif wanted_on_demand:
        if len(names) > 1:
            fail(f"the on-demand check {wanted_on_demand[0]} runs alone, without further names")
        project = {**project, "test_run_limit": project.get("on_demand_run_limit", project["test_run_limit"])}
        end_leftovers(project.get("test_binaries", []))
        busy = busy_processes()
        if busy:
            fail(f"the on-demand check {names[0]} runs alone; these tests, builds and bakes still run:\n" + "\n".join(busy))
        head = git("rev-parse", "--short=12", "HEAD")
    if check_type == "SUITE":
        commands, label = [(command, []) for command in suite_commands(project)], "suite"
    elif check_type == "TEST":
        commands, label = test_commands(project, wanted, exact), " ".join(names)
    else:
        table = command_table()
        if names[0] not in table:
            fail(f"tools/project.toml: the command '{names[0]}' is not in [commands]. Report the missing binding for project-update.")
        commands, label = [(table[names[0]], [])], names[0]
    graphics = bool(project.get("graphics_tests")) if check_type == "SUITE" else uses_graphics(project, names + wanted)
    record = record if check_type in RUN_RECORDS and not must_fail and not wanted_on_demand else None
    start = tree_state() if step_id or record else None
    began = time.monotonic()
    code, outputs, cases, hung = 0, [], [], False
    for command, expected in commands:
        required = check_type != "COMMAND" or writes_report(command, project)
        run_code, output, log, found, stuck = run_once(command, project, plan, graphics, required)
        code, hung = code or run_code, hung or stuck
        outputs.append(output)
        if exact and found is not None and len(commands) > 1:
            if any(state in ("passed", "failed") and case not in expected for case, state, _ in found):
                found.append(("the run", "error", f"unexpected results for {expected}"))
        cases = None if found is None or cases is None else cases + found
    output = "\n".join(outputs)
    seconds = time.monotonic() - began
    command = " && ".join(cmd if isinstance(cmd, str) else subprocess.list2cmdline(cmd) for cmd, _ in commands)
    extra = []
    if must_fail:
        if hung:
            counts, text = False, "no failing run: the run hung"
        else:
            report = check_type == "COMMAND" and cases is not None
            counts, text = fails_as_expected(cases, wanted[0] if wanted else None, contains, code if check_type == "COMMAND" and not report else None, exact)
        extra = ["expect: fail"] + ([] if counts else ["counts: no"]) + ([f"mutation: {mutation}"] if mutation else [])
        evidence_code = 1 if counts else 0
        code, text = (0 if counts else 1), f"{text}, full output: {log}, {run_time(seconds)}"
    else:
        code, text, block = summary(code, output, cases, wanted, log, project, plan, contains, hung, exact)
        evidence_code = code
        ran = ran_names(text) if record and code == 0 and check_type == "SUITE" else ()
        if check_type == "SUITE":
            text += "\n" + count_line([text], plan)
        if record and (line := record_run(record[0], record[1], check_type, label, code == 0, start, ran)):
            text += "\n" + line
        text += "\n" + end_lines(text, block, seconds)
    if step_id:
        extra += run_lines(names, seconds, start[1] and tree_state() == start)
        append_evidence(plan, step_id, label, command, evidence_code, output, extra, start[0])
    if step_id and demand and wanted_on_demand and not must_fail:
        problems = Problems(plan)
        text += "\n" + record_on_demand(problems, step_id, wanted_on_demand[0], code == 0, head)
        problems.save()
        commit(f"On demand check recorded: {plan['id']} {step_id}", [problems.path], verify=False)
    return code, "\n".join([*skipped, text])


def mutate(check_type, name, patch, plan, step_id, contains):
    """Runs a test or a command as a run that must fail on the tree with a patch, then takes the patch back. The work tree is clean
    before and after."""
    hold_run()
    if not clean_tree():
        fail(unclean())
    if not Path(patch).is_file():
        fail(f"the patch {patch} does not exist")
    code, output = shell(["git", "apply", "--check", patch])
    if code != 0:
        fail(f"the patch {patch} does not apply:\n{output}")
    git("apply", patch)
    try:
        return execute(check_type, name, plan, step_id, contains, True, patch, demand=True)
    finally:
        code, output = shell(["git", "apply", "-R", patch])
        if code != 0 or not clean_tree():
            fail(f"the patch {patch} did not go back cleanly, restore the files by hand:\n{output}")


def changed_tests(base):
    """The names of the test files that changed or came since the commit `base`, committed or not. A test file lies
    in a test folder of a language of the project, in a folder named `tests`, outside the test support folder, and is
    no shared module."""
    project = load_project()
    support = str(project.get("test_support", "")).strip("/")
    changed = set(git("diff", "--name-only", "--diff-filter=d", base).splitlines())
    changed |= set(git("ls-files", "--others", "--exclude-standard").splitlines())
    names = []
    for path in sorted(changed):
        parts = path.split("/")
        stem, dot, extension = parts[-1].rpartition(".")
        if "tests" not in parts[:-1] or not dot or stem in ("mod", "common", "lib", "main"):
            continue
        if support and path.startswith(support + "/"):
            continue
        for language in project.get("language", []):
            folders = language.get("tests", [])
            extensions = language.get("extensions", [])
            if f".{extension}" in extensions and any(path.startswith(folder.rstrip("/") + "/") for folder in folders):
                names.append(Path(path))
                break
    return names


USAGE = (
    'usage: python -m tools.test [<name or "TEST <name> passes"> ...] [--contains] [--step <step>]'
    ' | <command name> or "COMMAND <name> passes" [--step <step>] | <name> --fails [--step <step>]'
    ' | <name> --mutation <patch> [--step <step>] | --worktree <path> [<name or check line> ...] [--contains] [--fails]'
    ' | --review [--worktree <path>] <exact test name> [...] | [--review] [--worktree <path>] --encoded <percent-encoded test name>'
    ' | --review [--worktree <path>] <command of review_commands> | [--review] [--worktree <path>] wait | --selftest'
)

# a call of a long tool waits this many seconds for its run, below the longest timeout of the shell tool of an agent
WAIT_LIMIT = 540
# the seconds between two looks at a detached run
WAIT_POLL = 2
# the exit code of a call that returns while its run still runs
STILL_RUNNING = 3
# the environment variable that marks each process of a detached run
DETACHED = "SETUP_DETACHED_RUN"


def wait_folder(tool, root=None):
    """The folder of the detached run of a tool in the Git folder of the worktree `root` that the run works on, else
    of this worktree. So each worktree holds one run of a tool, whichever worktree started it."""
    if root is None or Path(root).resolve() == ROOT.resolve():
        return git_dir() / f"setup-{short(tool)}-run"
    code, output = shell(["git", "-C", str(root), "rev-parse", "--absolute-git-dir"])
    if code != 0:
        fail(f"{root} has no Git folder:\n{output}")
    return Path(output.strip()) / f"setup-{short(tool)}-run"


def module(tool):
    """The module of a tool: a name of the setup tools folder, or the dotted name of a tool of `project_tools`."""
    return tool if "." in tool else f"tools.{tool}"


def short(tool):
    return tool.rpartition(".")[2]


def tool_packages():
    """The packages of the tools that wait for a nested run: `tools` and the folder of `project_tools`."""
    own = load_project().get("project_tools") if PROJECT_FILE.exists() else None
    return ("tools.", *([f"{own}."] if own else []))


def command_line(tool, args):
    return " ".join([f"python -m {module(tool)}", *(f'"{arg}"' if not arg or " " in arg else arg for arg in args)])


def run_about(folder):
    """The command line and the worktree of the detached run in `folder`, from its run file."""
    lines = read(folder / "run.txt").split("\n") if (folder / "run.txt").exists() else []
    return f"run: {lines[1] if len(lines) > 1 else 'unknown'}\nworktree: {lines[2] if len(lines) > 2 and lines[2] else 'unknown'}"


def nested():
    """Whether this call runs in the foreground: inside a detached run, in a pipeline, or below another tool of the
    setup that waits for it itself."""
    import psutil

    if os.environ.get(DETACHED) or os.environ.get("CI"):
        return True
    me = psutil.Process()
    own = me.cmdline()[1:]
    packages = tool_packages()
    for process in me.parents():
        try:
            line = process.cmdline()
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
        if line[1:] != own and any(flag == "-m" and name.startswith(packages) for flag, name in zip(line, line[1:])):
            return True
    return False


def wait_hint(tool, prefix=()):
    return command_line(tool, [*prefix, "wait"])


def detach(tool, args, root=None, prefix=(), folder=None):
    """Starts `python -m <module of the tool> <args>` as a run that outlives the shell call, then waits for it as `wait`
    does. `root` is the worktree that the run works on, and `prefix` holds the options of its `wait` call."""
    root = Path(root or ROOT).resolve()
    folder = folder or wait_folder(tool, root)
    holder = lock_state(folder / "run.txt", set())
    if holder and not (folder / "exit.txt").exists():
        fail(f"a run of python -m {module(tool)} for this worktree still runs as {holder.partition(':')[0]}:\n{run_about(folder)}\ncall {wait_hint(tool, prefix)}")
    folder.mkdir(parents=True, exist_ok=True)
    for name in ("exit.txt", "output.txt", "run.txt"):
        (folder / name).unlink(missing_ok=True)
    if subprocess.run([sys.executable, "-m", "tools.test", "--launch", tool, str(root), *args], cwd=ROOT).returncode != 0:
        fail(f"the run of python -m {module(tool)} did not start")
    return wait_run(tool, folder=folder, prefix=prefix)


def launch(tool, root, args):
    """Starts the keeper of a detached run in its own process group and returns, so the keeper has no live parent that
    the end of the shell call ends."""
    folder = wait_folder(tool, root)
    env = {**os.environ, DETACHED: "1", "PYTHONIOENCODING": "utf-8"}
    command = [sys.executable, "-m", "tools.test", "--keep", tool, root, *args]
    with open(folder / "output.txt", "wb") as output:
        options = {"cwd": ROOT, "env": env, "stdin": subprocess.DEVNULL, "stdout": output, "stderr": subprocess.STDOUT}
        if os.name != "nt":
            process = subprocess.Popen(command, start_new_session=True, **options)
        else:
            flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
            try:
                process = subprocess.Popen(command, creationflags=flags | subprocess.CREATE_BREAKAWAY_FROM_JOB, **options)
            except PermissionError:
                process = subprocess.Popen(command, creationflags=flags, **options)
    write(folder / "run.txt", f"{process_key(process.pid)}\n{command_line(tool, args)}\n{Path(root).as_posix()}\n")
    return 0


def keep(tool, root, args):
    """Runs the tool of a detached run and writes its exit code for `wait`."""
    code = subprocess.run([sys.executable, "-m", module(tool), *args], cwd=ROOT).returncode
    write(wait_folder(tool, root) / "exit.txt", f"{code}\n")
    return code


def wait_run(tool, limit=WAIT_LIMIT, poll=WAIT_POLL, folder=None, prefix=()):
    """Waits max `limit` seconds for the detached run of the tool in its folder, by default of this worktree. Prints
    the command line and the worktree of the run, then its output, and returns its exit code. Prints `still running`
    and returns `STILL_RUNNING` at the limit."""
    folder = folder or wait_folder(tool)
    start = time.monotonic()
    while True:
        if (folder / "exit.txt").exists():
            print(run_about(folder))
            print((folder / "output.txt").read_text(encoding="utf-8", errors="replace").rstrip())
            return int(read(folder / "exit.txt").strip())
        if not (folder / "run.txt").exists():
            fail(f"no run of python -m {module(tool)} for this worktree")
        holder = lock_state(folder / "run.txt", set())
        if holder is None:
            print(run_about(folder))
            print((folder / "output.txt").read_text(encoding="utf-8", errors="replace").rstrip())
            fail(f"the run of python -m {module(tool)} ended without an exit code")
        if time.monotonic() - start >= limit:
            print(f"still running as {holder.partition(':')[0]}:\n{run_about(folder)}\ncall {wait_hint(tool, prefix)}")
            return STILL_RUNNING
        time.sleep(poll)


WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
NAME_PARTS = re.compile(r"[\s:./]+")
# the definition of a function in a test file: its keyword, then its name
DEFINITION = re.compile(r"\b(?:fn|def|func|function)\s+([A-Za-z_][A-Za-z0-9_]*)")


def test_texts(project, root=None):
    """The path relative to `root` and the text of each file in the test folders of each language."""
    root = root or ROOT
    for language in project.get("language", []):
        extensions = tuple(language.get("extensions", []))
        for folder in language.get("tests", []):
            for path in (root / folder).rglob("*"):
                if path.suffix in extensions and path.is_file():
                    yield path.relative_to(root), path.read_text(encoding="utf-8", errors="replace")


def test_words(project):
    """The words of the files in the test folders of each language and the parts of their paths, which name each test
    without a build. None when no language names a test folder."""
    words, found = set(project.get("feature_tests", {})), False
    for path, text in test_texts(project):
        found = True
        words |= set(path.with_suffix("").parts)
        words |= set(WORD.findall(text))
    return words if found else None


def test_functions(project, root=None):
    """The names of the functions that the test files of `root` define, and the tests of `feature_tests`. None when
    no test file exists."""
    names, found = set(project.get("feature_tests", {})), False
    for _, text in test_texts(project, root):
        found = True
        names |= set(DEFINITION.findall(text))
    return names if found else None


def name_parts(name):
    return [part for part in NAME_PARTS.split(name) if part]


def unknown_names(names, words, contains=False, stems=()):
    if words is None:
        return [name for name in names if not name_parts(name)]

    def known(part):
        return any(part in word for word in words) if contains else part in words

    def valid(name):
        parts = name_parts(name)
        if not parts or name in stems and name.startswith("-"):
            return False
        if name in stems and name in words:
            return True
        return all(known(part) for part in parts)

    return [name for name in names if not valid(name)]


def check_selector(name):
    if not name.strip() or name.startswith("-") or name.endswith(("/", "\\")) or Path(name).is_absolute() or ".." in Path(name).parts:
        fail(f"invalid test selector: {name!r}")
    if (ROOT / name).is_dir():
        fail(f"test selector names a folder: {name!r}")


def select_tests(project, names, contains, review, changed=()):
    from tools import agent_guard

    command = project.get("test_list")
    if review and command:
        allowed = [project["commands"][key] for key in project.get("review_commands", [])]
        if command not in allowed and (not (ROOT / ".agents/source/agents/reviewer.md").is_file() or agent_guard.bash_refusal("reviewer", command)):
            command = None
    if command and not contains:
        catalogue = existing_tests(project)
        if catalogue is None:
            fail("test_list failed, no test ran")
        additional = []
        for path in changed:
            found = [full for full in catalogue if matches(full.partition(" ")[0], path.stem)]
            if not found:
                functions = DEFINITION.findall(read(ROOT / path))
                found = [name for name in functions if name in catalogue or qualified_names(catalogue, name)]
            if not found:
                fail(f"test_list has no test for changed file {path}")
            additional.extend(found)
        selected = []
        for index, name in enumerate([*names, *additional]):
            check_selector(name)
            if not catalogue[name] and name not in project.get("feature_tests", {}):
                options = qualified_names(catalogue, name)
                if not options:
                    fail(f"unknown test name in test_list: {name!r}")
                if len(options) > 1:
                    fail(f"ambiguous test name in test_list: {name!r} matches {options!r}")
                name = options[0]
                check_selector(name)
            if index >= len(names) and name in selected:
                continue
            if catalogue[name] > 1 or name in selected:
                fail(f"ambiguous test name in test_list: {name!r}")
            selected.append(name)
        return selected, True
    stems = dict.fromkeys(path.stem for path in changed)
    if stems:
        names = list(dict.fromkeys([*names, *stems]))
    if review:
        refusal = review_refusal("TEST", names, [], test_functions(project))
        if refusal:
            fail(refusal + "\n" + USAGE)
    unknown = unknown_names(names, test_words(project), contains, stems)
    if unknown:
        fail(f"no command and no test has the name {', '.join(name if name.strip() else repr(name) for name in unknown)}; this run built nothing\n" + USAGE)
    return names, False


def review_refusal(check_type, names, args, functions, commands=()):
    """The refusal of a run of a reviewer: it runs only the whole name of a test function of `functions` or its
    qualified path, or one command of `commands`, never the suite, another command, an empty name or a folder word,
    and writes no evidence. The runner filters by a part of the name, so a folder word or a crate word runs nearly
    each test."""
    if "--step" in args or "--mutation" in args:
        return "a review run writes no evidence and applies no patch: drop --step and --mutation"
    if "--contains" in args:
        return "a review run takes whole test names: drop --contains"
    if check_type == "COMMAND" and len(names) == 1 and names[0] in commands:
        return None
    if check_type != "TEST" or not names:
        return "a review run takes only named tests and one command of review_commands: the suite and another command run in the step or the plan close"
    broad = [name for name in names if not re.fullmatch(r"(?:\w+ (?=\w+[:./]))?\w+(?:[:./]+\w+)*", name) or not functions or name_parts(name)[-1] not in functions]
    if broad:
        shown = ", ".join(f'"{name}"' for name in broad)
        return f"a review run takes the name of a test function or its qualified path, not {shown}: an empty name, a folder or a crate runs nearly each test"
    return None


def worktree_target(path):
    """The root of the main repository or of a plan worktree that `path` names, and the line with its path, its branch
    and its head commit. Fails for each other path."""
    root = setup_root(path) if path else None
    if root is None or os.path.normcase(os.path.abspath(path)) != os.path.normcase(str(root)):
        fail(f"--worktree takes the root of a plan worktree of this repository, not {path}")
    code, commit_id = shell(["git", "-C", str(root), "rev-parse", "--short=12", "HEAD"])
    _, name = shell(["git", "-C", str(root), "symbolic-ref", "--short", "-q", "HEAD"])
    if code != 0:
        fail(f"{root} has no head commit")
    return root, f"worktree: {root.as_posix()}\nbranch: {name.strip() or 'detached'}\nhead: {commit_id.strip()}"


# a run that `run_in_worktree` started stays in the root of its worktree
IN_WORKTREE = "SETUP_TEST_IN_WORKTREE"


def review_worktree(review, worktree, here=None, chosen=None):
    """The worktree of a run: a review run without --worktree runs the main repository, which holds the start code.
    A run that `run_in_worktree` started in a named worktree stays there."""
    if os.environ.get(IN_WORKTREE) if chosen is None else chosen:
        return worktree
    from tools import agent_guard

    main = agent_guard.main_root().resolve()
    here = (here or ROOT).resolve()
    if review and worktree is None and os.path.normcase(str(main)) != os.path.normcase(str(here)):
        return main.as_posix()
    return worktree


def run_in_worktree(path, args):
    """Runs the test tool of a worktree with the other arguments there, after a line with the path and the head commit.
    A run in another worktree writes no evidence and applies no patch."""
    if "--step" in args or "--mutation" in args:
        fail("a run with --worktree writes no evidence and applies no patch: drop --step and --mutation")
    root, header = worktree_target(path)
    # a review run prints the worktree line in the run of the worktree itself
    if "--review" not in args:
        print(header, flush=True)
    return subprocess.run([sys.executable, "-m", "tools.test", *args], cwd=root, env={**os.environ, IN_WORKTREE: "1"}).returncode


def worktree_cases():
    """The worktree option and the guard of the reviewer on the test runs that name a worktree."""
    from tools import agent_guard

    errors = []
    root, header = worktree_target(str(ROOT))
    head_id = git("rev-parse", "--short=12", "HEAD")
    if root != ROOT.resolve() or f"worktree: {ROOT.resolve().as_posix()}" not in header or f"head: {head_id}" not in header:
        errors.append(f"--worktree of this root: {header}")
    for path in (str(ROOT / "docs"), str(ROOT.parent), ""):
        try:
            worktree_target(path)
            errors.append(f"--worktree {path!r} passed")
        except Fail:
            pass
    worktree = (agent_guard.main_root() / ".worktrees" / "M012-P021-sample").as_posix()
    main = agent_guard.main_root().resolve()
    for review, given, here, wanted in (
        (True, None, Path(worktree), main.as_posix()),
        (True, None, main, None),
        (True, worktree, main, worktree),
        (False, None, Path(worktree), None),
    ):
        if review_worktree(review, given, here, False) != wanted:
            errors.append(f"the worktree of a run with review {review}, --worktree {given} in {here}: {review_worktree(review, given, here, False)}, expected {wanted}")
    if review_worktree(True, None, Path(worktree), True) is not None:
        errors.append("a review run that a run with --worktree started must stay in its worktree")
    for command, allowed in (
        (f"python -m tools.test --review --worktree {worktree} route_save", True),
        (f'python -m tools.test --review --worktree "{worktree}" "TEST route_save passes"', True),
        ("python -m tools.test --review wait", True),
        (f"python -m tools.test --review --worktree {worktree} wait", True),
        (f"python -m tools.test --worktree {worktree} route_save", False),
        (f"python -m tools.test --review --worktree {agent_guard.main_root().parent.as_posix()}/other route_save", False),
        (f"python -m tools.test --review --worktree {worktree} route_save && git push", False),
        ("python -m tools.check docs/plans/sample/plan.md", True),
        (f'python -m tools.check "{worktree}/docs/plans/sample/plan.md" docs/rulesets/REVIEW_RULES.md', True),
        ("python -m tools.check", False),
        ("python -m tools.check --lint-only", False),
        ("python -m tools.check --format-only docs/rulesets/REVIEW_RULES.md", False),
        ("python -m tools.check src/main.rs", False),
        ("python -m tools.check docs/rulesets/REVIEW_RULES.md src/main.rs", False),
    ):
        refusal = agent_guard.bash_refusal("reviewer", command)
        if (refusal is None) != allowed:
            errors.append(f"guard of the reviewer on '{command}': {refusal}")
    return errors, 22


def name_cases():
    """A bare name runs a command of the table, else a test, and a name of neither fails before any build. A review
    run takes only named tests."""
    errors = []
    table = {"lint_selftest": "python -m tools.lint selftest"}
    words = {"src", "app", "tests", "route_save", "agent"}
    cases = [
        ("a command name", type_and_names(["lint_selftest"], table), ("COMMAND", ["lint_selftest"])),
        ("a test name", type_and_names(["route_save"], table), ("TEST", ["route_save"])),
        ("a check line", type_and_names(["TEST lint_selftest passes"], table), ("TEST", ["lint_selftest"])),
        ("an unknown name", unknown_names(["route_save", "agent::route_save", "rout_sav"], words), ["rout_sav"]),
        ("a part with --contains", unknown_names(["route_", "xyz"], words, contains=True), ["xyz"]),
        ("no test folder", unknown_names(["rout_sav"], None), []),
        ("an empty name", unknown_names(["", " ", "::"], words), ["", " ", "::"]),
        ("an empty name without a test folder", unknown_names(["", "route_save"], None), [""]),
        ("the functions of a test file", sorted(DEFINITION.findall("#[test]\nfn route_save() {}\nasync fn load_all()\ndef helper(x):\nlet fname = 1;")), ["helper", "load_all", "route_save"]),
    ]
    errors += [f"{title}: {found}, expected {wanted}" for title, found, wanted in cases if found != wanted]
    try:
        type_and_names(["lint_selftest", "route_save"], table)
        errors.append("a command name beside a test name must fail")
    except Fail:
        pass
    functions = {"route_save", "load_all"}
    review = [
        ("a named rerun", ("TEST", ["route_save"]), [], False),
        ("a qualified path", ("TEST", ["agent::route_save", "crate sample::load_all"]), [], False),
        ("a full run", ("SUITE", []), [], True),
        ("a command", ("COMMAND", ["lint_selftest"]), [], True),
        ("a run with evidence", ("TEST", ["route_save"]), ["--step", "S01"], True),
        ("an empty name", ("TEST", [""]), [], True),
        ("a blank name", ("TEST", [" "]), [], True),
        ("a separator only", ("TEST", ["::"]), [], True),
        ("a crate or folder word", ("TEST", ["agent"]), [], True),
        ("a folder path", ("TEST", ["tests/agent"]), [], True),
        ("a part of a name", ("TEST", ["route_"]), [], True),
        ("a run with --contains", ("TEST", ["route_save"]), ["--contains"], True),
        ("a project without test files", ("TEST", ["route_save"]), [], True),
        ("a command of review_commands", ("COMMAND", ["fast_selftest"]), [], False),
        ("a command of review_commands with evidence", ("COMMAND", ["fast_selftest"]), ["--step", "S01"], True),
    ]
    for title, (check_type, names), args, refused in review:
        found = review_refusal(check_type, names, args, None if title == "a project without test files" else functions, ["fast_selftest"])
        if (found is not None) != refused:
            errors.append(f"the review run of {title}: {found}")
    code, output, _ = run_limited(f'"{sys.executable}" -c "raise SystemExit(127)"', 10)
    if code != 127 or "project-update" not in output:
        errors.append("missing command without project-update guidance")
    return errors, len(cases) + 2 + len(review)


def summary_cases():
    """A run with one failure ends with its summary line and the failed test, read from a sample report."""
    import tempfile

    global rerun
    errors = []
    report = (
        '<testsuites><testsuite name="crate"><testcase classname="crate" name="sample::one"/>'
        '<testcase classname="crate" name="sample::two"><failure message="panicked at two">left: 1</failure></testcase>'
        "</testsuite></testsuites>"
    )
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "junit.xml"
        write(path, report)
        cases = report_cases(path)
    own, rerun = rerun, lambda case, project, plan, exact: (RUNS - 1, ["two-again.log"])
    try:
        code, text, block = summary(1, "", cases, [], "sample.log", {"test_run_limit": 1}, None)
    finally:
        rerun = own
    lines = (text + "\n" + end_lines(text, block)).split("\n")
    wanted = ["summary: passed 1, failed 1, full output: sample.log", FAILED_HEADING, "- crate sample::two: fails each time, logs: sample.log two-again.log"]
    if code != 1 or lines[-3:] != wanted:
        errors.append(f"the end of a run with one failure: {lines[-3:]}, expected {wanted}")
    if end_lines("passed 2\nran 2: a, b", []) != "summary: passed 2":
        errors.append(f"the end of a passed run: {end_lines('passed 2', [])}")
    if end_lines("passed 2\nran 2: a, b", [], 83.4) != "summary: passed 2, run time 83 s":
        errors.append(f"the run time of a passed run: {end_lines('passed 2', [], 83.4)}")
    return errors, 3


def evidence_cases():
    """A run with `--step` writes its block with its run time into the evidence file and leaves it uncommitted: the
    head stays. The step close accepts the newest passed run of a check on a committed tree while only records of the
    tools changed since, read from one sample evidence file."""
    import tempfile

    global pass_changes
    before = git("rev-parse", "HEAD")
    head = before[:12]
    errors, changes = [], []
    own, pass_changes = pass_changes, lambda commit_hash: changes
    try:
        with tempfile.TemporaryDirectory() as folder:
            plan = {"id": "M001-P001", "dir": Path(folder)}
            blocks = [("route_save", 0, 12.34, True), ("lint", 0, 1, False), ("load_all", 0, 1, True), ("load_all", 1, 1, True)]
            for name, code, seconds, committed in blocks:
                append_evidence(plan, "S01", name, "sample", code, "ok", run_lines([name], seconds, committed), head)
            text = read(evidence_path(plan, "S01"))
            cases = [
                ("a passed run on a committed tree", "route_save", True),
                ("a passed run beside an uncommitted file", "lint", False),
                ("a failed run after a passed run", "load_all", False),
                ("a check without a run", "route_load", False),
            ]
            for title, name, wanted in cases:
                note = evidence_pass(plan, "S01", "COMMAND", [name])
                if (note is not None) != wanted or (note and head not in note):
                    errors.append(f"the evidence of {title}: {note}")
            changes.append("src/route.rs")
            if evidence_pass(plan, "S01", "COMMAND", ["route_save"]) is not None:
                errors.append("the evidence of a passed run before a change must not hold")
    finally:
        pass_changes = own
    if f"=== run\nname: route_save\ncommand: sample\nhead: {head}\nseconds: 12.3\n{COMMITTED_LINE}\nexit: 0" not in text:
        errors.append(f"the evidence of a run: {text!r}")
    if git("rev-parse", "HEAD") != before:
        errors.append("a run with --step made a commit")
    return errors, 7


def record_cases():
    """A gate accepts the recorded pass of the suite or of a command while only records of the tools changed since its
    commit, and a test of that suite pass only when the names of the pass hold it. A run on an uncommitted file that is
    no such record records no pass, and a failed run ends an earlier pass."""
    import tempfile

    import tools._lib as lib

    global tree_state
    errors, changes = [], []
    head = git("rev-parse", "--short=12", "HEAD")
    own, lib.pass_changes = lib.pass_changes, lambda commit_hash: changes
    own_state, tree_state = tree_state, lambda: (head, True)
    try:
        with tempfile.TemporaryDirectory() as folder:
            sample = Problems({"dir": Path(folder), "archived": True})
            lines = [
                record_run(sample, "run", "SUITE", "suite", False, (head, True)),
                record_run(sample, "run", "SUITE", "suite", True, (head, False), ["crate sample::one"]),
                record_run(sample, "run", "COMMAND", "lint", True, ("0" * 12, True)),
            ]
            if lines[0] is not None or any("no pass recorded" not in line for line in lines[1:]) or sample.records or suite_tests(sample).exists():
                errors.append(f"a failed run without a pass, a run on an uncommitted file and a run across a commit record nothing: {lines} {sample.records}")
            record_run(sample, "plan", "SUITE", "suite", True, (head, True), ["crate sample::one", "crate sample::two"])
            record_run(sample, "plan", "COMMAND", "lint", True, (head, True))
            cases = [
                ("the suite", "SUITE", "", True),
                ("a test of the suite pass", "TEST", "one", True),
                ("a test that the suite pass does not name", "TEST", "three", False),
                ("a command with a pass", "COMMAND", "lint", True),
                ("a command without a pass", "COMMAND", "build", False),
                ("a manual check", "MANUAL", "look", False),
            ]
            for title, check_type, name, wanted in cases:
                note = accepted_pass(sample, check_type, name)
                if (note is not None) != wanted or (note and head not in note):
                    errors.append(f"the recorded pass of {title}: {note}")
            if accepted_tests(sample) != ["crate sample::one", "crate sample::two"]:
                errors.append(f"the tests of the accepted suite pass: {accepted_tests(sample)}")
            changes.append("src/route.rs")
            held = [title for title, check_type, name, _ in cases if accepted_pass(sample, check_type, name)]
            if held or accepted_tests(sample):
                errors.append(f"a pass must not hold after a change: {held}")
            changes.clear()
            record_run(sample, "plan", "SUITE", "suite", True, (head, True))
            if not accepted_pass(sample, "SUITE") or accepted_pass(sample, "TEST", "one"):
                errors.append("a suite pass without a test report holds for the suite and for no test")
            line = record_run(sample, "run", "SUITE", "suite", False, (head, True))
            if line != f"recorded suite failed run suite {head}" or accepted_pass(sample, "SUITE") or not accepted_pass(sample, "COMMAND", "lint"):
                errors.append(f"a failed suite run ends the suite pass only: {line}")
    finally:
        lib.pass_changes, tree_state = own, own_state
    text = "# P\n\n## Verification\n- TEST lint passes\n- COMMAND build passes\n"
    if [recorded_command(text, name) for name in ("build", "lint")] != [True, False]:
        errors.append("the test tool records a command of the plan verification only")
    found = [input_changes(["src/a.rs", "assets/scene.bin", "docs/scene.md"], {"on_demand_inputs": {"perf_scene": ["assets/**", "docs/scene.md"]}}, name) for name in ("perf_scene", "perf_other", None)]
    if found != [["assets/scene.bin", "docs/scene.md"], None, None]:
        errors.append(f"the changed input files of an on-demand check: {found}")
    tables = [({"perf_scene": ["assets/**"]}, True), ({}, True), ({"perf_other": ["assets/**"]}, False), ({"perf_scene": []}, False), ({"perf_scene": "assets/**"}, False), (["perf_scene"], False)]
    refused = [table for table, wanted in tables if (not input_errors({"on_demand": ["perf_scene"], "on_demand_inputs": table})) != wanted]
    if refused:
        errors.append(f"the check of the binding on_demand_inputs: {refused}")
    plan = "docs/plans/M001-P001-route"
    records = [f"{plan}/plan.md", f"{plan}/progress.md", f"{plan}/problems.md", f"{plan}/evidence/S01-test.txt", "docs/milestones/M001-route.md", "docs/milestones/PROGRESS.md", "docs/memories/MEM-run.md", "docs/MEMORY.md", "docs/IDEAS.md"]
    others = ["docs/ARCHITECTURE.md", "docs/design/PROJECT.md", "docs/guide/routes.md", f"{plan}/extensions.md", "src/route.rs", "tests/data/route.md", "tests/route_test.py", "tools/project.toml"]
    if pass_files(records + others) != others:
        errors.append(f"the files that end a recorded pass: {pass_files(records + others)}")
    return errors, len(cases) + 8 + len(tables)


def wait_cases():
    """`wait` prints `still running` for an active run and the output and the exit code of an ended run."""
    import contextlib
    import io
    import tempfile

    errors = []
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)
        about = "run: python -m tools.sample --review --worktree sample/a name_a\nworktree: sample/a"
        prefix = ["--review", "--worktree", "sample/a"]
        other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        try:
            write(folder / "run.txt", f"{process_key(other.pid)}\npython -m tools.sample --review --worktree sample/a name_a\nsample/a\n")
            printed = io.StringIO()
            with contextlib.redirect_stdout(printed):
                code = wait_run("sample", limit=0.3, poll=0.1, folder=folder, prefix=prefix)
            wanted = f"still running as process {other.pid}:\n{about}\ncall python -m tools.sample --review --worktree sample/a wait\n"
            if code != STILL_RUNNING or printed.getvalue() != wanted:
                errors.append(f"the wait for an active run: {code} {printed.getvalue()!r}")
            try:
                detach("sample", ["--review", "--worktree", "sample/a", "name_b"], folder=folder, prefix=prefix)
                errors.append("a second run for the same worktree must be refused")
            except Fail as error:
                if about not in str(error) or "call python -m tools.sample --review --worktree sample/a wait" not in str(error):
                    errors.append(f"the refusal of a second run must name the first run and its worktree: {error}")
            write(folder / "output.txt", "passed 2\nexit: 0\n")
            write(folder / "exit.txt", "0\n")
            printed = io.StringIO()
            with contextlib.redirect_stdout(printed):
                code = wait_run("sample", limit=0.3, poll=0.1, folder=folder)
            if code != 0 or printed.getvalue() != f"{about}\npassed 2\nexit: 0\n":
                errors.append(f"the wait for an ended run: {code} {printed.getvalue()!r}")
        finally:
            end_tree(other.pid)
        repository = folder / "other"
        repository.mkdir()
        shell(["git", "init", "-q", str(repository)])
        found = wait_folder("sample", repository)
        if found.resolve() != (repository / ".git" / "setup-sample-run").resolve() or wait_folder("sample") != git_dir() / "setup-sample-run":
            errors.append(f"the run folder of another worktree lies in its own Git folder: {found}")
    return errors, 4


def failure_cases():
    """A run with two failing tests in the middle lists both with message and log, and each later result counts."""
    global rerun
    errors = []
    names = [f"crate sample::{word}" for word in ("one", "two", "three", "four", "five")]
    cases = [(name, "failed" if name.endswith(("two", "four")) else "passed", f"panicked at {name.split('::')[-1]}" if name.endswith(("two", "four")) else "") for name in names]
    own, rerun = rerun, lambda case, project, plan, exact: (RUNS - 1, [f"{case.split('::')[-1]}-again.log"])
    try:
        code, text, block = summary(1, "", cases, [], "sample.log", {"test_run_limit": 1}, None)
    finally:
        rerun = own
    if code != 1 or "passed 3, failed 2" not in text:
        errors.append(f"the counts of a run with two failures: {text}")
    for word in ("two", "four"):
        if f"--- fails each time: crate sample::{word}. A steady defect. Logs: sample.log {word}-again.log" not in text or f"panicked at {word}" not in text:
            errors.append(f"the failure {word} lacks its message or its logs: {text}")
    if ran_names(text) != set(names):
        errors.append(f"the tests that ran after the failures: {sorted(ran_names(text))}")
    wanted = [FAILED_HEADING] + [f"- crate sample::{word}: fails each time, logs: sample.log {word}-again.log" for word in ("two", "four")]
    if failure_block(block) != "\n".join(wanted):
        errors.append(f"the end block of a run with two failures: {failure_block(block)}")
    line, missing = count_text(set(names), set(names) | {"crate sample::six"})
    if line != "tests: 5 ran of 6 that exist" or missing != ["crate sample::six"]:
        errors.append(f"the count of the tests that ran: {line} {missing}")
    line, missing = count_text(set(names), None)
    if "5 ran" not in line or "test_list" not in line or missing:
        errors.append(f"the count without test_list: {line}")
    return errors, 7


def must_fail_cases():
    """A run that must fail takes one test or one command. A command counts by its exit code, and a bug step with a
    command acceptance needs its failing run before a passing run, read from a sample evidence file."""
    errors = []
    project = {"test_report": "report.xml"}
    refusals = [
        ("one command", "COMMAND", ["lint_selftest"], project, False),
        ("one command without a test report", "COMMAND", ["lint_selftest"], {}, False),
        ("one test", "TEST", ["route_save"], project, False),
        ("one test without a test report", "TEST", ["route_save"], {}, True),
        ("two tests", "TEST", ["route_save", "load_all"], project, True),
        ("the suite", "SUITE", [], project, True),
    ]
    for title, check_type, names, bindings, refused in refusals:
        found = must_fail_refusal(check_type, names, bindings)
        if (found is not None) != refused:
            errors.append(f"the run that must fail of {title}: {found}")
    counts = [
        ("a command that fails", fails_as_expected(None, "lint_selftest", False, 1)[0], True),
        ("a command that passes", fails_as_expected(None, "lint_selftest", False, 0)[0], False),
        ("a test without a report", fails_as_expected(None, "route_save", False)[0], False),
        ("a command whose build failed before its report", fails_as_expected(None, None, False)[0], False),
        ("a command with a failed test in its report", fails_as_expected([("crate a::one", "passed", ""), ("crate a::two", "failed", "")], None, False)[0], True),
        ("a command with a passing report", fails_as_expected([("crate a::one", "passed", "")], None, False)[0], False),
    ]
    runner = {"test_command": "python -m tools.cargo nextest run --workspace {names}", "test_report": "report.xml"}
    counts += [
        ("the report of a runner command", writes_report("python -m tools.cargo nextest run -p game_client", runner), True),
        ("the report of a chain with the runner", writes_report("python -m tools.cargo check && python -m tools.cargo nextest run -p a", runner), True),
        ("the report of another command", writes_report("python -m tools.lint selftest", runner), False),
        ("the report without test_report", writes_report("python -m tools.cargo nextest run -p a", {"test_command": runner["test_command"]}), False),
    ]
    errors += [f"the count of {title}: {found}" for title, found, wanted in counts if found != wanted]

    def block(expect, code):
        return f"=== run\nname: lint_selftest\ncommand: python -m tools.lint selftest\nhead: abc\nexpect: {expect}\nexit: {code}\ndate: now\noutput:\nout\n=== end\n"

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        plan = {"id": "M001-P002", "dir": Path(folder)}
        gates = [
            ("a command with a passing run only", "COMMAND", block("pass", 0), True),
            ("a command with a failing run before a passing run", "COMMAND", block("fail", 1) + block("pass", 0), False),
            ("a command with a failing run after a passing run", "COMMAND", block("pass", 0) + block("fail", 1), True),
            ("a manual check", "MANUAL", "", False),
        ]
        for title, check_type, text, refused in gates:
            write(evidence_path(plan, "S01"), text)
            found = failing_run_error(plan, "S01", check_type, "lint_selftest")
            if (found is not None) != refused:
                errors.append(f"the gate of {title}: {found}")
    return errors, len(refusals) + len(counts) + len(gates)


def feature_cases():
    """A test of `feature_tests` runs with its own command, also alone after a failure, and the suite adds it."""
    project = {"test_suite": "runner all", "test_command": "runner {names}", "feature_tests": {"gauge": "runner --feature x gauge"}}
    cases = [
        ("shared and own tests", test_commands(project, ["alpha", "gauge", "beta"]), [("runner alpha beta", ["alpha", "beta"]), ("runner --feature x gauge", ["gauge"])]),
        ("an own test alone", test_commands(project, ["gauge"]), [("runner --feature x gauge", ["gauge"])]),
        ("one name per call", test_commands({**project, "test_command": "runner {name}"}, ["alpha", "gauge"]), [("runner alpha", ["alpha"]), ("runner --feature x gauge", ["gauge"])]),
        ("the suite", suite_commands(project), ["runner all", "runner --feature x gauge"]),
        ("the suite without the key", suite_commands({"test_suite": "runner all"}), ["runner all"]),
    ]
    errors = [f"{title}: {found}, expected {wanted}" for title, found, wanted in cases if found != wanted]
    return errors, len(cases)


def demand_cases():
    errors = []
    project = {"test_suite": "runner all", "on_demand": ["gauge", "perf_scene"], "feature_tests": {"gauge": "runner --feature x gauge", "probe": "runner --feature y probe"}}
    if suite_commands(project) != ["runner all", "runner --feature y probe"]:
        errors.append(f"the suite with an on-demand feature test: {suite_commands(project)}")
    kept, lines = demand_split(project, "COMMAND", ["perf_scene", "lint_selftest"])
    if kept != ["lint_selftest"] or lines != [skip_line("COMMAND", "perf_scene")] or '"COMMAND perf_scene passes" --step' not in lines[0]:
        errors.append(f"the split of a gate run: {kept} {lines}")
    gated = [(check_type, name) for check_type in ("TEST", "COMMAND", "MANUAL") for name in ("gauge", "perf_scene", "probe") if demand_target(check_type, name, project)]
    if gated != [("TEST", "gauge"), ("TEST", "perf_scene"), ("COMMAND", "gauge"), ("COMMAND", "perf_scene")]:
        errors.append(f"the gates must ask a recorded pass of an on-demand TEST or COMMAND line: {gated}")
    home, worktree, other = ROOT.resolve() / "sample-home", ROOT.resolve() / "sample-home" / ".worktrees" / "M001-P001", ROOT.resolve() / "sample-other"
    processes = [
        (11, str(worktree / "target" / "debug" / "deps" / "fight-0a1b.exe")),
        (12, str(home / "target" / "debug" / "deps" / "agent-2c3d.exe")),
        (13, str(home / "target" / "debug" / "deps" / "own-4e5f.exe")),
        (14, str(other / "target" / "debug" / "deps" / "fight-0a1b.exe")),
        (15, str(worktree / "target" / "release" / "app.exe")),
        (16, None),
    ]
    found = busy_lines(processes, [home, worktree], ["target/*/deps/*", "target/*/app*"], {13})
    wanted = [f"11 {(worktree / 'target/debug/deps/fight-0a1b.exe').as_posix()}", f"12 {(home / 'target/debug/deps/agent-2c3d.exe').as_posix()}", f"15 {(worktree / 'target/release/app.exe').as_posix()}"]
    if found != wanted:
        errors.append(f"the test processes of each worktree: {found}, expected {wanted}")
    rules = [{"program": "make", "label": "build"}, {"program": "modeler", "label": "bake", "flags": ["--background", "-b"], "root_variable": "BAKE_ROOT"}]
    make, modeler = ["C:/tools/make.exe", "app"], ["C:/Modeler/modeler.exe", "--background", "--python", "bake.py"]
    builds = [
        (21, "make.exe", str(worktree), make, None),
        (22, "make.exe", str(worktree), make, None),
        (23, "make.exe", str(home / "lib"), ["make", "check"], None),
        (24, "make.exe", str(home), make, None),
        (25, "modeler.exe", str(home), modeler, {"BAKE_ROOT": str(worktree)}),
        (26, "modeler.exe", str(other), ["C:/Modeler/modeler.exe"], None),
        (27, "python.exe", str(worktree), ["python", "-m", "tools.timing"], None),
        (28, "modeler.exe", str(other), modeler, None),
        (29, "cc.exe", str(worktree), ["cc", "main.c"], None),
    ]
    found = build_lines(builds, [home, worktree], {24}, rules)
    wanted = [
        f"21 build in {worktree.as_posix()} (make app)",
        f"23 build in {home.as_posix()} (make check)",
        f"25 bake in {worktree.as_posix()} (modeler --background --python bake.py)",
        "28 bake outside the worktrees (modeler --background --python bake.py)",
    ]
    if found != wanted:
        errors.append(f"the builds and bakes of each worktree: {found}, expected {wanted}")
    head = git("rev-parse", "--short=12", "HEAD")
    sample = Problems({"dir": ROOT / "sample-plan", "archived": True})
    for line in (f"- manual passed S01 perf_scene {head} 2026-12-02", f"- on demand passed S02 perf_scene {head} 2026-12-02"):
        sample.records.append(sample.parse(line, 1))
    sample.record(ON_DEMAND_RECORDS[1], "F02", "perf_scene", head)
    found = demand_errors([sample], ["perf_scene", "perf_other"], "python -m tools.plan_close check")
    wanted = [
        "the on-demand check perf_scene has no current pass: run python -m tools.plan_close check perf_scene",
        "the on-demand check perf_other has no current pass: run python -m tools.plan_close check perf_other",
    ]
    if found != wanted:
        errors.append(f"the gate of the on-demand lines without a current pass: {found}, expected {wanted}")
    return errors, 6


def spike_cases():
    """A spike of a plan writes its logs into the plan folder of the worktree of that plan."""
    import tempfile

    errors = []
    with tempfile.TemporaryDirectory() as folder:
        home = Path(folder)
        plan_dir = home / ".worktrees" / "M012-P021" / "docs" / "plans" / "M012-P021-sample"
        plan_dir.mkdir(parents=True)
        cases = [
            ("a spike of the plan", "spike/M012-P021-R01", plan_dir / "tmp" / LOG_FOLDER),
            ("a spike outside a plan", "spike/M012-R01", None),
            ("a spike of a plan without worktree", "spike/M012-P022-R01", None),
            ("a plan branch", "plan/M012-P021", None),
            ("a detached head", "", None),
        ]
        errors += [f"{title}: {spike_logs(name, home)}, expected {wanted}" for title, name, wanted in cases if spike_logs(name, home) != wanted]
    return errors, len(cases)


def lock_cases():
    """A live run holds the lock: a second run gets its line and ends no process. A lock of an ended run goes."""
    import tempfile

    errors = []
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / RUN_LOCK
        other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        try:
            write(path, f"{process_key(other.pid)}\npython -m tools.test sample_test\n")
            holder = claim(path, "second run")
            if holder != f"process {other.pid}: python -m tools.test sample_test" or other.poll() is not None:
                errors.append(f"the lock of a live run: {holder}, the run lives: {other.poll() is None}")
        finally:
            end_tree(other.pid)
        if claim(path, "next run") is not None or lock_state(path, {os.getpid()}) != "own":
            errors.append(f"the lock of an ended run must go to the next run: {read(path)}")
        if claim(path, "same run") is not None:
            errors.append("a second claim of the same run must pass")
        release(path)
        if path.exists():
            errors.append("the release must remove the own lock")
    return errors, 4


def slot_cases():
    """A run that uses the graphics card waits while each slot is held, prints the wait and then takes a slot."""
    import contextlib
    import io
    import tempfile

    errors = []
    project = {"graphics_tests": ["agent_*", "client_*", "!*_selftest"], "graphics_slots": 2, "test_run_limit": 60}
    cases = ((["agent_mode"], True), (["route_save", "client_tests"], True), (["route_save"], False), ([], False), (["client_selftest"], False))
    for names, wanted in cases:
        if uses_graphics(project, names) != wanted:
            errors.append(f"the graphics use of {names}: {not wanted}, expected {wanted}")
    with tempfile.TemporaryDirectory() as folder:
        paths = slot_paths(project, Path(folder))
        others = [subprocess.Popen([sys.executable, "-c", f"import time; time.sleep({seconds})"]) for seconds in (3, 60)]
        try:
            for path, other in zip(paths, others):
                write(path, f"{process_key(other.pid)}\nother worktree: runner {other.pid}\n")
            printed = io.StringIO()
            with contextlib.redirect_stdout(printed):
                slot, lines = take_slot(project, "this run", Path(folder), poll=0.5)
            if slot != paths[0] or not lines or not lines[0].startswith("waiting for a free graphics slot, all 2 are held"):
                errors.append(f"the wait for a slot: {slot} {lines}")
            if f"runner {others[1].pid}" not in printed.getvalue() or "took a graphics slot" not in printed.getvalue():
                errors.append(f"the printed wait: {printed.getvalue()}")
            release(slot)
        finally:
            for other in others:
                end_tree(other.pid)
    return errors, 7


def selftest():
    from tools.test_runner_test import runner_cases

    errors, count = runner_cases()
    for cases in (worktree_cases, name_cases, failure_cases, must_fail_cases, summary_cases, feature_cases, demand_cases, spike_cases, lock_cases, slot_cases, wait_cases, evidence_cases, record_cases):
        found, number = cases()
        errors += found
        count += number
    if errors:
        fail("test selftest failed:\n" + "\n".join(errors))
    print(f"test selftest passed: {count} checks")


def type_and_names(args, table=None):
    """The type of a run and its names. A check line of a plan gives its type; a bare name is a command of the
    command table, else a test."""
    if not args:
        return "SUITE", []
    table = command_table() if table is None else table
    checks = [parse_check(arg) or ("COMMAND" if arg in table else "TEST", arg) for arg in args]
    if any(check_type == "MANUAL" for check_type, _ in checks):
        fail("a MANUAL check runs through the step gate or the plan close, not through the test tool")
    if any(check_type == "COMMAND" for check_type, _ in checks):
        if len(checks) != 1:
            fail("a COMMAND check runs alone\n" + USAGE)
        return "COMMAND", [checks[0][1]]
    return "TEST", [name for _, name in checks]


def must_fail_refusal(check_type, names, project):
    """The refusal of a run that must fail: it takes one test or one command. A test needs `test_report`, so the tool
    can tell a failed test from a failed build."""
    if check_type not in MUST_FAIL_TYPES or len(names) != 1:
        return "a run that must fail takes one test or one command"
    if check_type == "TEST" and not project.get("test_report"):
        return "a run that must fail needs test_report in tools/project.toml, so the tool can tell a failed test from a failed build"
    return None


def recorded_command(text, name):
    """Whether the Verification section of the plan text names the command, so the plan gates run it."""
    lines = (section(text, "Verification") or "").split("\n")
    return ("COMMAND", name) in [parse_check(line[2:]) for line in lines if line.startswith("- ")]


def run_record(check_type, names, step_id):
    """The problems of the plan of this worktree and the id for the record of a run of the suite or of a command of
    the plan verification, with the text of the problems before the run and the id of the plan. None outside the
    worktree of a plan, for a run that another worktree started, and for a run with `--step`, which makes no commit."""
    if step_id or check_type not in RUN_RECORDS or not in_worktree() or os.environ.get(IN_WORKTREE):
        return None
    plan = active_plan()
    if not plan or not (plan["dir"] / "problems.md").is_file() or check_type == "COMMAND" and not recorded_command(plan["text"], names[0]):
        return None
    try:
        problems = Problems(plan)
    except Fail:
        return None
    return problems, "run", problems.text, plan["id"]


def run(args):
    if args == ["--selftest"]:
        selftest()
        return 0
    if args[:1] == ["--launch"]:
        return launch(args[1], args[2], args[3:])
    if args[:1] == ["--keep"]:
        return keep(args[1], args[2], args[3:])
    review = "--review" in args
    args = [arg for arg in args if arg != "--review"]
    rest = list(args)
    worktree = take_option(rest, "--worktree")
    worktree = review_worktree(review, worktree)
    root = worktree_target(worktree)[0] if worktree is not None else ROOT.resolve()
    prefix = [*(["--review"] if review else []), *(["--worktree", worktree] if worktree is not None else [])]
    if rest == ["wait"]:
        return wait_run("test", folder=wait_folder("test", root), prefix=prefix)
    if not nested():
        return detach("test", [*(["--review"] if review else []), *args], root, prefix)
    if worktree is not None:
        return run_in_worktree(worktree, [*(["--review"] if review else []), *rest])
    if review:
        print(worktree_target(str(ROOT))[1], flush=True)
        if any(arg in rest for arg in ("--step", "--mutation", "--contains")):
            fail("a review run takes exact names without evidence or a patch\n" + USAGE)
    args = rest
    step_id = take_option(args, "--step")
    patch = take_option(args, "--mutation")
    must_fail = "--fails" in args or patch is not None
    contains = "--contains" in args
    if args[:1] == ["--encoded"]:
        if len(args) != 2:
            fail(USAGE)
        try:
            check_type, names = "TEST", [unquote(args[1], errors="strict")]
        except UnicodeDecodeError:
            fail("invalid UTF-8 test name")
    else:
        check_type, names = type_and_names([arg for arg in args if arg not in ("--fails", "--contains")])
    if review and check_type != "TEST":
        refusal = review_refusal(check_type, names, rest, None, load_project().get("review_commands", []))
        if refusal:
            fail(refusal + "\n" + USAGE)
    refusal = must_fail_refusal(check_type, names, load_project()) if must_fail else None
    if refusal:
        fail(refusal + "\n" + USAGE)
    plan = None
    if step_id:
        plan = require_plan()
        state = progress_row(plan, step_id)["State"]
        if state != "in progress":
            fail(f"step {step_id} has state {state}. Evidence is written for a step in progress only")
    record = None if review or must_fail else run_record(check_type, names, step_id)
    if patch:
        code, output = mutate(check_type, names, patch, plan, step_id, contains)
    else:
        code, output = execute(check_type, names, plan, step_id, contains, must_fail, demand=True, review=review, record=record)
    if record and record[0].text != record[2]:
        commit_records(record[0], record[3])
    print(output)
    print(f"exit: {code}")
    return code


if __name__ == "__main__":
    main(run)
