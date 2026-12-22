import ast
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path
from urllib.parse import quote, unquote

import yaml

from tools._lib import PROJECT_FILE, ROOT, active_plan, any_match, fail, git_dir, load_project, main, plan_diff, plan_ranges, read, run as shell, words, write

EXCLUDED = ("denial of service", "rate limits", "resource exhaustion")
DEPENDENCY_LIST = "dependency list"
DEPENDENCY_INSTRUCTIONS = "Check the source, version and known advisories of each new or changed dependency."
USAGE = """usage: python -m tools.security <scope <commit> | audit [--due] | audit-status | selftest>
scope: run it with the start commit of the plan. It follows the field security of the plan of the worktree. A boundary applies when a path glob or a pattern matches
  a changed file or line, or with match = "all" when both match in one file. A manifest glob match applies alone.
  Moves and indentation changes cancel. Both names of a renamed file count. The report omits the source text.
audit: always run the audit command. audit --due: run it unless a current pass exists.
audit-status: report the state without a run. Only passed returns zero.
states: unconfigured (no command), failed (inspect the result locally), stale (no valid result, age at the limit,
  clock behind the result or inputs changed), passed (current inputs within the age limit)"""
AUDIT_RECORD = "setup-dependency-audit.json"
DEFAULT_DAYS = 7
PLAN_MODES = ("close", "skip")
SKIPPED, REVIEWED = "security skipped", "security reviewed"


def binding(project):
    return project.get("security", {})


def binding_errors(project):
    table = binding(project)
    if not isinstance(table, dict):
        return ["tools/project.toml: [security] must be a table"]
    found = []
    label = "tools/project.toml: [security]"
    if "audit" in table and not (isinstance(table["audit"], str) and table["audit"].strip()):
        found.append(f"{label} audit must be one command line")
    if "audit_max_age_days" in table:
        days = table["audit_max_age_days"]
        if type(days) is not int or days < 1 or "audit" not in table:
            found.append(f"{label} audit_max_age_days needs a positive integer and an audit command")
    if not is_text_list(table.get("manifests", [])):
        found.append(f"{label} manifests must be a list of globs")
    include = table.get("include", [])
    if not is_text_list(include) or any(item not in EXCLUDED for item in include):
        found.append(f"{label} include must be a list of {', '.join(EXCLUDED)}")
    boundaries = table.get("boundary", [])
    if not isinstance(boundaries, list):
        return found + [f"{label} boundary must be a list of [[security.boundary]] tables"]
    for number, entry in enumerate(boundaries, 1):
        name = f"tools/project.toml: [[security.boundary]] {number}"
        if not isinstance(entry, dict):
            found.append(f"{name} must be a table")
            continue
        for key in ("name", "instructions"):
            if not (isinstance(entry.get(key), str) and entry[key].strip()):
                found.append(f"{name}: {key} must be a text")
        paths, patterns = entry.get("paths", []), entry.get("patterns", [])
        if not is_text_list(paths) or not is_text_list(patterns) or not (paths or patterns):
            found.append(f"{name}: paths and patterns must be lists of text, and one of them must hold an entry")
            continue
        if not isinstance(entry.get("critical", False), bool):
            found.append(f"{name}: critical must be true or false")
        mode = entry.get("match", "any")
        if mode not in ("any", "all"):
            found.append(f"{name}: match must be 'any' or 'all'")
        elif mode == "all" and not (paths and patterns):
            found.append(f"{name}: match 'all' needs both paths and patterns")
        for pattern in patterns:
            try:
                re.compile(pattern)
            except re.error as error:
                found.append(f"{name}: the pattern {pattern} is no regular expression: {error}")
    return found


def is_text_list(value):
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def touched(table, files, lines):
    found = []
    for entry in table.get("boundary", []):
        paths = entry.get("paths", [])
        both = entry.get("match") == "all"
        matched = [] if both else [name for name in files if any_match(name, paths)]
        reasons = [f"path {name}" for name in matched]
        for name, changes in lines.items():
            if both and not any_match(name, paths):
                continue
            for pattern in entry.get("patterns", []):
                if any(re.search(pattern, line) for line in changes):
                    reasons.append(f"{'path and pattern' if both else 'pattern'} {pattern} in {name}")
                    matched.append(name)
        if reasons:
            found.append((entry["name"], entry["instructions"], reasons, matched))
    manifests = [name for name in files if any_match(name, table.get("manifests", []))]
    if manifests:
        note = "The plan gate runs the dependency audit." if "audit" in table else "Dependency audit unconfigured."
        found.append((DEPENDENCY_LIST, f"{DEPENDENCY_INSTRUCTIONS} {note}", manifests, manifests))
    return found


def bound(table):
    return bool(table.get("boundary") or table.get("manifests"))


def touched_paths(found):
    return sorted({name for item in found for name in item[3]})


def demanded(table, found):
    """The touched boundaries that need a review at the close of a plan with `security: skip`: the dependency list and
    each boundary with `critical = true`."""
    critical = {DEPENDENCY_LIST, *(entry["name"] for entry in table.get("boundary", []) if entry.get("critical"))}
    return [item[0] for item in found if item[0] in critical]


def plan_mode(plan):
    return plan["meta"].get("security") or "close"


def plan_errors(meta, name, table, running):
    """The errors of the fields `security` and `security_reason` of a plan. A running plan and a project without
    boundaries and manifests need neither field."""
    mode, reason = meta.get("security", ""), meta.get("security_reason", "")
    if not mode and not reason and (running or not bound(table)):
        return []
    errors = []
    if mode not in PLAN_MODES:
        errors.append(f"{name}: the field 'security' must be close or skip")
    try:
        plain = isinstance(reason, str) and yaml.safe_load(f"x: {reason}") == {"x": reason}
    except yaml.YAMLError:
        plain = False
    if not plain or not 1 <= words(reason) <= 25 or ". " in reason:
        errors.append(f"{name}: the field 'security_reason' must be one plain sentence of max 25 words that YAML reads as it stands")
    return errors


def owed(table, found, mode):
    """The touched boundaries that need a security verdict of the plan review: each one for `close`, the ones of
    `demanded` for `skip`."""
    return demanded(table, found) if mode == "skip" else [item[0] for item in found]


def verdict_errors(table, found, mode, reviewed, place):
    """The error of a plan whose real diff touched a boundary of `owed` without a security verdict of its plan review."""
    names = owed(table, found, mode)
    if not names or reviewed:
        return []
    start = "security: skip does not hold, the plan" if mode == "skip" else "no security review: the plan"
    return [f"{start} touched {', '.join(names)}: start the plan review again with python -m tools.plan_close reviewed in {place}"]


def changed_lines(diff, extensions):
    files = {}
    source, hunk = None, False
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            source, hunk = None, False
        elif not hunk and line.startswith(("--- ", "+++ ")):
            name = line[4:].rstrip("\t")
            if name.startswith('"'):
                name = ast.literal_eval("b" + name.encode().decode("ascii", "backslashreplace")).decode("utf-8", "replace")
            if name != "/dev/null" and name.endswith(tuple(extensions)):
                source = name
        elif line.startswith("@@ "):
            hunk = True
        elif source and hunk and line.startswith(("+", "-")):
            added, removed = files.setdefault(source, ([], []))
            (added if line[0] == "+" else removed).append(line[1:])
    return {name: remaining(added, removed) for name, (added, removed) in files.items()}


def remaining(added, removed):
    moved = Counter(line.strip() for line in added) & Counter(line.strip() for line in removed)

    def kept(lines, budget):
        out = []
        for line in lines:
            if budget[line.strip()] > 0:
                budget[line.strip()] -= 1
            else:
                out.append(line)
        return out

    return kept(added, moved.copy()) + kept(removed, moved.copy())


def scope_text(table, files, lines, skip=False):
    """The scope text of a diff. With `skip`, the plan has `security: skip`: only a manifest or a critical boundary
    gives a review, and the text names each other touched path for the milestone review."""
    found = touched(table, files, lines)
    if not found:
        if not bound(table):
            return "security review: no, no boundaries or manifests configured"
        return f"security review: no, no match in {len(files)} changed paths and {len(lines)} source diffs"
    forced = demanded(table, found)
    if skip and not forced:
        return "security review: no, the plan has security: skip. The plan merge records for the milestone review: " + " ".join(touched_paths(found))
    out = ["security review: yes"]
    if skip:
        out.append(f"security: skip does not hold, the plan touched {', '.join(forced)}")
    for name, instructions, reasons, _ in found:
        out.append(f"boundary {name}: {'; '.join(reasons)}")
        out.append(f"  {instructions}")
    include = table.get("include", [])
    excluded = [item for item in EXCLUDED if item not in include]
    out.append(f"included: {', '.join(include) or 'none'}")
    out.append(f"excluded: {', '.join(excluded) or 'none'}")
    return "\n".join(out)


def git_paths(*args, cwd=None):
    result = subprocess.run(["git", "--literal-pathspecs", *args], cwd=cwd or ROOT, capture_output=True)
    if result.returncode:
        fail(f"security: git {args[0]} failed to list paths")
    return set(result.stdout.decode("utf-8", "surrogateescape").split("\0")) - {""}


def changed_paths(start, end, names=None, cwd=None):
    if names == []:
        return set()
    return git_paths("diff", "--name-only", "--no-renames", "-z", start, *([end] if end else []), "--", *(names or []), cwd=cwd)


def audit_signature(table):
    patterns = table.get("manifests", [])
    entries = [table["audit"], patterns]
    if patterns:
        for name in sorted(git_paths("ls-files", "-co", "--exclude-standard", "-z")):
            if not any_match(name, patterns):
                continue
            path = ROOT / name
            if not path.is_file():
                continue
            if not path.resolve().is_relative_to(ROOT):
                fail(f"dependency audit: manifest outside the checkout: {name}")
            with path.open("rb") as handle:
                entries.append([name, hashlib.file_digest(handle, "sha256").hexdigest()])
    return hashlib.sha256(json.dumps(entries).encode()).hexdigest()


def audit_status(table):
    if "audit" not in table:
        return "unconfigured", "no audit command in [security]"
    try:
        record = json.loads(read(git_dir() / AUDIT_RECORD))
    except (OSError, ValueError):
        return "stale", "no readable local result"
    if not isinstance(record, dict) or type(record.get("time")) is not int or type(record.get("exit")) is not int:
        return "stale", "invalid local result"
    try:
        signature = audit_signature(table)
    except OSError:
        return "stale", "cannot read current manifests"
    if record.get("signature") != signature:
        return "stale", "command or manifest changed"
    if record["exit"] != 0:
        return "failed", f"last run exited with {record['exit']}"
    days = table.get("audit_max_age_days", DEFAULT_DAYS)
    age = int(time.time()) - record["time"]
    if age < 0:
        return "stale", "local result has a future date"
    state = "passed" if age < days * 86400 else "stale"
    return state, f"age {age // 86400} days, limit {days} days"


def audit_errors(table, files=None):
    if "audit" not in table:
        print("dependency audit:", ", ".join(audit_status(table)))
        return []
    if files is not None and not any(any_match(name, table.get("manifests", [])) for name in files):
        if "audit_max_age_days" not in table:
            return []
        return run_audit(table, due=True)
    return run_audit(table)


def run_audit(table, due=False):
    if due or "audit" not in table:
        state, detail = audit_status(table)
        if state == "unconfigured":
            return [f"dependency audit: {state}, {detail}"]
        print(f"dependency audit: {state}, {detail}")
        if state == "passed":
            return []
    path = git_dir() / AUDIT_RECORD
    try:
        signature = audit_signature(table)
        path.unlink(missing_ok=True)
        code, _ = shell(table["audit"])
        if code == 0 and signature != audit_signature(table):
            return ["dependency audit: stale, manifest changed during the audit"]
        write(path, json.dumps({"signature": signature, "time": int(time.time()), "exit": code}) + "\n")
    except OSError as error:
        return [f"dependency audit: failed, {error}"]
    if code != 0:
        return [f"dependency audit: failed, exit {code}. Inspect the [security] audit command locally."]
    print("dependency audit: passed")
    return []


def project_binding():
    project = load_project() if PROJECT_FILE.exists() else {}
    found = binding_errors(project)
    if found:
        fail("\n".join(found))
    return binding(project)


def extensions():
    project = load_project() if PROJECT_FILE.exists() else {}
    return [extension for entry in project.get("language", []) for extension in entry.get("extensions", [])]


def scope(commit, skip=False):
    """The scope text of the commits of the plan itself since the commit: the touched trust boundaries, or that no
    security review runs."""
    return plan_scope(project_binding(), extensions(), commit, skip=skip)


def plan_scope(table, extensions, commit, cwd=None, skip=False):
    """The scope text of the changes that `plan_diff` gives since the commit. A sync of the milestone branch adds none."""
    diff = plan_diff(commit, ["-U0", "--no-prefix", "--no-color", "--no-renames"], cwd)
    files = git_paths("ls-files", "-o", "--exclude-standard", "-z", cwd=cwd)
    for start, end, names in plan_ranges(commit, cwd):
        files.update(changed_paths(start, end, names, cwd))
    return scope_text(table, sorted(files), changed_lines(diff, extensions), skip)


def range_changes(extensions, start, end, cwd=None):
    """The changed paths and the changed source lines between two commits."""
    code, diff = shell(["git", "diff", "-U0", "--no-prefix", "--no-color", "--no-renames", start, end], cwd=cwd)
    if code != 0:
        fail(f"security: git diff {start} {end} failed:\n{diff.strip()}")
    return sorted(changed_paths(start, end, cwd=cwd)), changed_lines(diff, extensions)


def range_touched(table, extensions, start, end, cwd=None):
    return touched(table, *range_changes(extensions, start, end, cwd))


def skipped_ids(plan_id, found):
    """The ids of the milestone record `security skipped`: the plan and each touched boundary path, quoted."""
    return [plan_id, *(quote(name) for name in touched_paths(found))]


def milestone_base(records, start, cwd=None):
    """The start of the open security scope of a milestone, and its records: the last security pass, else `start`."""
    for index in reversed(range(len(records))):
        ids = records[index]["ids"]
        if records[index]["type"] == REVIEWED and ids and shell(["git", "merge-base", "--is-ancestor", ids[0], "HEAD"], cwd=cwd)[0] == 0:
            return ids[0], records[index + 1:]
    return start, records


def milestone_scope(table, extensions, records, start, cwd=None):
    """The inputs of the security review of a milestone: the start commit, the recorded paths of each plan with
    `security: skip` first, then the scope text of the boundary diff."""
    base, later = milestone_base(records, start, cwd)
    lines = [f"start commit: {base}"]
    for record in later:
        if record["type"] == SKIPPED:
            lines.append(f"read first, plan {record['ids'][0]} had no security review: " + " ".join(unquote(name) for name in record["ids"][1:]))
    return "\n".join([*lines, scope_text(table, *range_changes(extensions, base, "HEAD", cwd))])


def milestone_errors(table, extensions, records, start, cwd=None):
    """The error of a milestone whose boundary diff changed since its start or since its last security pass."""
    if not bound(table) or not range_touched(table, extensions, milestone_base(records, start, cwd)[0], "HEAD", cwd):
        return []
    return ["the boundary diff of the milestone has no passed security review, run python -m tools.milestone_close security"]


SAMPLE = {
    "audit": "python -c \"pass\"",
    "manifests": ["deps.lock", "**/deps.toml"],
    "include": ["resource exhaustion"],
    "boundary": [
        {"name": "peer messages", "paths": ["src/net/**"], "patterns": [r"\bFromPeer\b"], "instructions": "Another player sends these messages."},
        {"name": "control socket", "paths": ["src/control.rs"], "instructions": "The socket binds to the loopback address."},
    ],
}


def sync_scopes(expect):
    """The scope after a sync that brings in a boundary line, and after a plan commit that moves a boundary line."""
    table = {"boundary": [{"name": "peer messages", "patterns": [r"\bFromPeer\b"], "instructions": "x"}]}
    with tempfile.TemporaryDirectory() as folder:

        def run_git(*args):
            code, output = shell(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *args], cwd=folder)
            if code != 0:
                fail(f"git {' '.join(args)} failed in the sample repository:\n{output}")
            return output.strip()

        def put(name, text, message):
            (Path(folder) / name).write_text(text, encoding="utf-8", newline="\n")
            run_git("add", "--", name)
            run_git("commit", "-q", "-m", message)

        run_git("init", "-q", "-b", "milestone")
        put("a.rs", "fn a() {\n    FromPeer;\n}\nfn b() {}\n", "start")
        run_git("checkout", "-q", "-b", "plan")
        base = run_git("rev-parse", "HEAD")
        put("c.rs", "fn c() {}\n", "plan change")
        run_git("checkout", "-q", "milestone")
        put("b.rs", "app.add_message::<FromPeer<Shout>>();\n", "other plan change")
        run_git("checkout", "-q", "plan")
        run_git("merge", "-q", "--no-ff", "-m", "sync", "milestone")
        synced = plan_scope(table, [".rs"], base, folder)
        put("a.rs", "fn a() {}\nfn b() {\n        FromPeer;\n}\n", "plan moves a line")
        later = plan_scope(table, [".rs"], base, folder)
        message = "peer input.rs"
        put(message, "FromPeer;\n", "new peer message")
        table["boundary"][0].update(match="all", paths=[message])
        added = plan_scope(table, [".rs"], base, folder)
        run_git("rm", "-q", "--", message)
        deleted = plan_scope(table, [".rs"], "HEAD", folder)
        put("deps.lock", "first\n", "add manifest")
        put("control socket.rs", "fn start() {}\n", "add boundary")
        run_git("mv", "deps.lock", "old list.txt")
        run_git("mv", "control socket.rs", "old.rs")
        run_git("commit", "-q", "-m", "move files outside configured paths")
        boundary = {**SAMPLE["boundary"][1], "paths": ["control socket.rs"]}
        renamed = plan_scope({**SAMPLE, "boundary": [boundary]}, [".rs"], "HEAD^", folder)
        expect("a renamed path retains its source boundary", "path control socket.rs" in renamed)
        expect("a renamed manifest retains the dependency review", "boundary dependency list: deps.lock" in renamed)
        names = changed_paths("HEAD^", "HEAD", cwd=folder)
        expect("the plan audit sees both names of each rename", names == {"control socket.rs", "old.rs", "deps.lock", "old list.txt"})
    return synced, later, added, deleted


def plan_checks(expect):
    """The plan field, the scope of a plan with `security: skip` and the demand of the plan gate."""
    critical = {**SAMPLE, "boundary": [SAMPLE["boundary"][0], {**SAMPLE["boundary"][1], "critical": True}]}
    usual = scope_text(SAMPLE, ["src/control.rs"], {}, skip=True)
    expect("a skipped plan gets no review and names its touched boundary path", usual.startswith("security review: no, the plan has security: skip") and usual.endswith(" src/control.rs"))
    expect("a plan marked close gets the review", scope_text(SAMPLE, ["src/control.rs"], {}).startswith("security review: yes"))
    for title, table, name in (("a manifest", SAMPLE, "deps.lock"), ("a critical boundary", critical, "src/control.rs")):
        forced = scope_text(table, [name], {}, skip=True)
        expect(f"a skipped plan with {title} gets the review after all", forced.startswith("security review: yes\nsecurity: skip does not hold"))
        found = touched(table, [name], {})
        expect(f"the plan gate asks a skipped plan with {title} for the review", "plan_close reviewed in tree" in " ".join(verdict_errors(table, found, "skip", False, "tree")))
        expect(f"a security verdict settles a skipped plan with {title}", verdict_errors(table, found, "skip", True, "tree") == [])
    control = touched(SAMPLE, ["src/control.rs"], {})
    expect("the plan gate accepts a skipped plan with a usual boundary", verdict_errors(SAMPLE, control, "skip", False, "tree") == [])
    for title, found in (("a usual boundary", control), ("a manifest alone", touched(SAMPLE, ["deps.lock"], {}))):
        expect(f"the plan gate asks a plan marked close with {title} for the review", "no security review: the plan touched" in " ".join(verdict_errors(SAMPLE, found, "close", False, "tree")))
        expect(f"a security verdict settles a plan marked close with {title}", verdict_errors(SAMPLE, found, "close", True, "tree") == [])
    expect("a plan marked close without a touched boundary owes no review", verdict_errors(SAMPLE, touched(SAMPLE, ["docs/guide.md"], {}), "close", False, "tree") == [])
    expect("critical must be a truth value", binding_errors({"security": {"boundary": [{**SAMPLE["boundary"][1], "critical": "yes"}]}}))
    expect("the critical binding passes", binding_errors({"security": critical}) == [])
    reason = "The plan changes shader files only."
    for title, meta, running, table, wanted in (
        ("a plan without the field in a project without boundaries", {}, False, {}, False),
        ("a running plan without the field", {}, True, SAMPLE, False),
        ("a draft without the field in a project with boundaries", {"security": "", "security_reason": ""}, False, SAMPLE, True),
        ("skip with a reason", {"security": "skip", "security_reason": reason}, False, SAMPLE, False),
        ("close without a reason", {"security": "close"}, False, SAMPLE, True),
        ("an unknown value", {"security": "later", "security_reason": reason}, True, SAMPLE, True),
        ("two sentences", {"security": "skip", "security_reason": "No boundary. No input."}, False, SAMPLE, True),
        ("a reason that YAML reads as a table", {"security": "skip", "security_reason": "Reads: nothing"}, False, SAMPLE, True),
    ):
        expect(f"the plan check of {title}", bool(plan_errors(meta, "plan.md", table, running)) == wanted)
    expect("a plan without the field takes close", plan_mode({"meta": {"security": ""}}) == plan_mode({"meta": {}}) == "close")


def milestone_checks(expect):
    """The security scope and the gate of a milestone: the recorded paths of a skipped plan, and a pass that holds
    until a boundary changes again."""
    with tempfile.TemporaryDirectory() as folder:

        def run_git(*args):
            code, output = shell(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *args], cwd=folder)
            if code != 0:
                fail(f"git {' '.join(args)} failed in the sample repository:\n{output}")
            return output.strip()

        def put(name, text):
            path = Path(folder) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8", newline="\n")
            run_git("add", "--", name)
            run_git("commit", "-q", "-m", name)
            return run_git("rev-parse", "--short=12", "HEAD")

        run_git("init", "-q", "-b", "milestone")
        start = put("readme.md", "start\n")
        expect("a milestone without a boundary change needs no security review", milestone_errors(SAMPLE, [".rs"], [], start, folder) == [])
        put("src/net/peer link.rs", "fn link() {}\n")
        skipped = {"type": SKIPPED, "ids": skipped_ids("M001-P001", touched(SAMPLE, ["src/net/peer link.rs"], {}))}
        expect("the milestone record of a skipped plan holds its touched boundary path", skipped["ids"] == ["M001-P001", "src/net/peer%20link.rs"])
        expect("a project without boundaries sees no demand", milestone_errors({}, [".rs"], [], start, folder) == [])
        expect("the milestone gate refuses a close without a passed security review", milestone_errors(SAMPLE, [".rs"], [skipped], start, folder))
        text = milestone_scope(SAMPLE, [".rs"], [skipped], start, folder).splitlines()
        expect("the milestone scope starts with the paths of the skipped plan",
               text[:3] == [f"start commit: {start}", "read first, plan M001-P001 had no security review: src/net/peer link.rs", "security review: yes"])
        passed = [skipped, {"type": REVIEWED, "ids": [run_git("rev-parse", "--short=12", "HEAD")]}]
        expect("a security pass opens the milestone gate", milestone_errors(SAMPLE, [".rs"], passed, start, folder) == [])
        put("notes.md", "notes\n")
        expect("a later change outside the boundaries keeps the pass", milestone_errors(SAMPLE, [".rs"], passed, start, folder) == [])
        put("src/control.rs", "fn bind() {}\n")
        expect("a later boundary change needs a new pass", milestone_errors(SAMPLE, [".rs"], passed, start, folder))
        later = milestone_scope(SAMPLE, [".rs"], passed, start, folder)
        expect("the next scope starts at the last pass", later.startswith(f"start commit: {passed[1]['ids'][0]}\nsecurity review: yes") and "peer link" not in later)
        expect("a pass outside the history counts for nothing", milestone_base([{"type": REVIEWED, "ids": ["0" * 12]}], start, folder)[0] == start)


def audit_checks(expect):
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)

        def check(title, args, expected, code=0):
            result, output = shell([sys.executable, "-B", *args], cwd=root)
            expect(f"{title} (exit {result}, expected {code} and {expected!r})", result == code and expected in output and "private detail" not in output)

        if shell(["git", "init", "-q"], cwd=root)[0]:
            fail("cannot initialize the audit sample repository")
        for name in ("tools/__init__.py", "tools/_lib.py", "tools/security.py"):
            write(root / name, read(ROOT / name))
        write(root / "gate.py", "import sys\nfrom tools.security import audit_errors, project_binding\n"
              "errors = audit_errors(project_binding(), sys.argv[1:] or None)\nprint(*errors)\nsys.exit(bool(errors))\n")
        write(root / "scan.py", "from pathlib import Path\nprint('private detail')\nraise SystemExit(3 if Path('problem').exists() else 0)\n")
        project = root / "tools/project.toml"
        status = ["-m", "tools.security", "audit-status"]
        audit = ["-m", "tools.security", "audit"]
        plan = ["gate.py", "src/fight.rs"]
        milestone = ["gate.py"]
        check("no command is unconfigured", status, "unconfigured", 1)
        check("a gate with no binding skips the audit", milestone, "unconfigured")
        check("an explicit audit needs a command", audit, "unconfigured", 1)
        command = json.dumps(f'"{sys.executable}" scan.py')
        config = f'[security]\naudit = {command}\nmanifests = ["**/deps.lock"]\n'
        write(project, config)
        write(root / "app/deps.lock", "first")
        check("no result is stale", status, "stale", 1)
        check("a manifest change runs the command", ["gate.py", "app/deps.lock"], "passed")
        write(root / "problem", "")
        check("a recent result skips a periodic run", [*audit, "--due"], "passed")
        check("a milestone always reruns the audit", milestone, "failed", 1)
        check("a failed audit replaces a previous pass", status, "failed", 1)
        check("an unchanged manifest skips the plan audit by default", plan, "")
        check("a manifest change still blocks the plan", ["gate.py", "app/deps.lock"], "failed", 1)
        write(project, config + "audit_max_age_days = 2\n")
        check("an overdue plan audit blocks a close on failure", plan, "failed", 1)
        (root / "problem").unlink()
        check("a periodic run refreshes a failure", [*audit, "--due"], "passed")
        check("a pass stays current", status, "passed")
        write(root / "app/deps.lock", "second")
        check("a new manifest invalidates the result", status, "stale", 1)
        check("the plan runs the due audit", plan, "passed")
        path = root / ".git" / AUDIT_RECORD
        record = json.loads(read(path))
        expect("the record omits the command and its output", set(record) == {"time", "exit", "signature"})
        for title, offset in (("future", 86400), ("expired", -2 * 86400)):
            write(path, json.dumps({**record, "time": int(time.time()) + offset}))
            check(f"a {title} result is stale", status, "stale", 1)
        write(path, "{")
        check("a broken record cannot pass", status, "stale", 1)
        check("an explicit audit refreshes stale results", audit, "passed")
        write(project, config.replace("scan.py", "other.py"))
        check("a command change invalidates the result", status, "stale", 1)


def selftest():
    failures, checks = [], []

    def expect(title, condition):
        checks.append(title)
        if not condition:
            failures.append(title)

    lines = {"src/fight.rs": ["    app.add_message::<FromPeer<Shout>>();"]}
    peer = touched(SAMPLE, list(lines), lines)
    expect("a new peer message outside the boundary paths touches the peer boundary", [item[0] for item in peer] == ["peer messages"])
    expect("a file of the boundary paths touches its boundary", [item[0] for item in touched(SAMPLE, ["src/control.rs"], {})] == ["control socket"])
    expect("a shader change prints no security review", scope_text(SAMPLE, ["assets/shaders/glow.wesl"], {}).startswith("security review: no"))
    text = scope_text(SAMPLE, ["src/net/link.rs"], {})
    expect("the scope names the instructions and the included categories", "Another player sends" in text and "included: resource exhaustion" in text and "excluded: denial of service, rate limits" in text)
    expect("a lock file change touches the dependency list", [item[0] for item in touched(SAMPLE, ["deps.lock"], {})] == [DEPENDENCY_LIST])
    expect("the scope warns of a missing command", "unconfigured" in scope_text({"manifests": ["deps.lock"]}, ["deps.lock"], {}))
    strict = {"boundary": [{**SAMPLE["boundary"][0], "match": "all"}]}
    expect("a path and a match in another file do not combine", not touched(strict, ["src/net/link.rs", *lines], lines))
    expect("a path alone does not meet all", not touched(strict, ["src/net/link.rs"], {}))
    expect("an unknown mode fails", binding_errors({"security": {"boundary": [{**SAMPLE["boundary"][0], "match": "both"}]}}))
    expect("all needs patterns", binding_errors({"security": {"boundary": [{**SAMPLE["boundary"][1], "match": "all"}]}}))
    for days in (0, True, 1.5):
        expect(f"bad interval {days} fails", binding_errors({"security": {**SAMPLE, "audit_max_age_days": days}}))
    expect("a periodic audit needs a command", binding_errors({"security": {"audit_max_age_days": 3}}))
    diff = "diff --git a.rs a.rs\n+++ a.rs\n@@ -0,0 +1 @@\n+FromPeer\ndiff --git a.md a.md\n+++ a.md\n@@ -0,0 +1 @@\n+FromPeer in a document\n"
    expect("only source changes count", changed_lines(diff, [".rs"]) == {"a.rs": ["FromPeer"]})
    quoted = 'diff --git a.rs a.rs\n+++ "a\\303\\244.rs"\n@@ -0,0 +1 @@\n+++FromPeer\n'
    expect("a quoted source path and a line starting with ++ count", changed_lines(quoted, [".rs"]) == {"a\xe4.rs": ["++FromPeer"]})
    expect("the sample binding passes", binding_errors({"security": SAMPLE}) == [])
    broken = {"include": ["memory safety"], "boundary": [{"name": "x", "patterns": ["("]}, {"name": "y", "instructions": "z"}]}
    expect("a wrong include, a missing text, a bad pattern and a boundary without paths fail", len(binding_errors({"security": broken})) == 4)
    synced, later, added, deleted = sync_scopes(expect)
    expect("a boundary line that a sync brought in gives no scope", synced.startswith("security review: no"))
    expect("a boundary line that the plan moved and indented gives no scope", later.startswith("security review: no"))
    for text in (added, deleted):
        expect("a matching addition or removal names the file and pattern", r"path and pattern \bFromPeer\b in peer input.rs" in text)
    plan_checks(expect)
    milestone_checks(expect)
    audit_checks(expect)
    if failures:
        fail("security selftest failed:\n" + "\n".join(failures))
    print(f"security selftest passed: {len(checks)} checks")


def run(args):
    if args == ["selftest"]:
        return selftest()
    if len(args) == 2 and args[0] == "scope":
        plan = active_plan()
        print(scope(args[1], bool(plan) and plan_mode(plan) == "skip"))
    elif args == ["audit-status"]:
        state, detail = audit_status(project_binding())
        print(f"dependency audit: {state}, {detail}")
        return int(state != "passed")
    elif args in (["audit"], ["audit", "--due"]):
        found = run_audit(project_binding(), due="--due" in args)
        if found:
            fail("\n".join(found))
    else:
        fail(USAGE)


if __name__ == "__main__":
    main(run)
