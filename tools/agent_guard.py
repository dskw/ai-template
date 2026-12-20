import fnmatch
import json
import os
import re
import subprocess
import sys
import tomllib

from tools._lib import PROJECT_FILE, ROOT, TOOL_COMMIT, any_match, fail, hook_input, main, main_root, read, read_meta, setup_root, split_hook

SHELL_OPERATORS = (";", "&", "|", "<", ">", "`", "$(", "\n")
# a share has a server name and a share name; an escaped line break of a text, for example \\n\\n, is no share
SHARE = r"\\\\[\w.-]+\\(?=[\w.$-])"
# an absolute path starts a token: a drive, a share, the home folder or a root folder
ABSOLUTE = re.compile(rf"""(?:^|(?<=[\s"'=(<>|;&,]))((?:[A-Za-z]:[\\/]|{SHARE}|//?|~(?=[\\/\s"']|$))[^\s"';&|<>()`]*)""")
# a root folder of a shell on Windows or on a Unix system; a different first part is no path, for example a pattern
# an absolute path in quotes is one token, also when it holds a space, for example "C:/Program Files/..."
QUOTED_ABSOLUTE = re.compile(rf"""(["'])((?:[A-Za-z]:[\\/]|{SHARE}|/|~/)[^"'\n]*)\1""")
ROOT_FOLDERS = {
    "tmp", "usr", "home", "etc", "var", "opt", "mnt", "dev", "proc", "root", "bin", "sbin", "srv", "run", "snap",
    "nix", "users", "windows", "private", "volumes", "library", "applications", "system",
}
ALLOWED_DEVICES = {"/dev/null", "/dev/stdout", "/dev/stderr"}
# a switch of a Windows command, for example /F, or its escaped form //c in a POSIX shell
SWITCH = re.compile(r"^//?[A-Za-z]{1,2}$")
# a shell loop: its word starts a command, and a do and a done follow
LOOP_START = r"(?:^|[;&|(\n]|\b(?:do|then|else)\s)\s*"
LOOP_BODY = r"(?=.*?[;\n]\s*do\s)(?=.*?\bdone\b)"
# a shell loop that waits: while or until around a sleep or a file test, or for around a sleep
# a loop of a script that waits: a while line or a for line with a colon before a call of sleep
# a loop word in a text is no loop
WAIT_LOOP = re.compile(
    rf"{LOOP_START}(?:while|until)\s{LOOP_BODY}(?=.*?(?:\bsleep\b|\[\[?\s|\btest\s))"
    rf"|{LOOP_START}for\b{LOOP_BODY}(?=.*?\bsleep\b)"
    r"|\b(?:while\b|for\s[^\n:]*\sin\s)[^\n]*:.*?\bsleep\s*\(",
    re.DOTALL,
)
# a variable that names a folder outside the repository
OUTSIDE_VARIABLES = re.compile(
    r"\$\{?(?:HOME|TEMP|TMP|TMPDIR|USERPROFILE|APPDATA|LOCALAPPDATA)\b|%(?:TEMP|TMP|USERPROFILE|APPDATA|LOCALAPPDATA|HOMEPATH)%"
    r"|\$env:(?:TEMP|TMP|USERPROFILE|APPDATA|LOCALAPPDATA|HOME)\b",
    re.IGNORECASE,
)


def toolchain_folders():
    """The folders of the tool chain that the project binding names: `toolchain_folders` and `dependency_source`."""
    if not PROJECT_FILE.exists():
        return []
    try:
        project = tomllib.loads(read(PROJECT_FILE))
    except tomllib.TOMLDecodeError:
        return []
    folders = list(project.get("toolchain_folders", []))
    if isinstance(project.get("dependency_source"), str):
        folders.append(project["dependency_source"])
    return [os.path.join(main_root(), os.path.expanduser(folder)) for folder in folders if isinstance(folder, str)]


def native(token):
    """The path of a token for this machine. A shell on Windows writes the drive C as /c/."""
    match = re.match(r"^/([A-Za-z])(/.*)?$", token)
    if os.name == "nt" and match:
        return f"{match.group(1)}:{match.group(2) or '/'}"
    if token.startswith("~"):
        return os.path.expanduser(token)
    return token


def is_path(token):
    if re.match(r"^[A-Za-z]:|^\\\\|^~", token):
        return True
    if SWITCH.match(token):
        return False
    parts = [part for part in token.split("/") if part]
    if not parts:
        return False
    first = parts[0].lower()
    return (os.name == "nt" and len(first) == 1 and first.isalpha()) or first in ROOT_FOLDERS


def inside(path, folders):
    path = os.path.normcase(os.path.abspath(path))
    for folder in folders:
        folder = os.path.normcase(os.path.abspath(folder))
        if path == folder or path.startswith(folder.rstrip(os.sep) + os.sep):
            return True
    return False


def outside_paths(command):
    """The absolute paths of a command outside the repository and the tool chain folders of the binding."""
    found = [match.group(0) for match in OUTSIDE_VARIABLES.finditer(command)]
    folders = [str(main_root())] + toolchain_folders()
    quoted = [match for match in QUOTED_ABSOLUTE.finditer(command) if is_path(match.group(2)) and match.group(2) not in ALLOWED_DEVICES]
    for match in quoted:
        if not inside(native(match.group(2)), folders):
            found.append(match.group(2))
    for match in reversed(quoted):
        command = command[: match.start()] + " " * len(match.group(0)) + command[match.end() :]
    for match in ABSOLUTE.finditer(command):
        token = match.group(1).rstrip(".,:")
        if token in ALLOWED_DEVICES or not is_path(token):
            continue
        if not inside(native(token), folders):
            found.append(token)
    return found


# a command that starts with a change into a folder: the folder is the root of the work of the command
CHANGE_FOLDER = re.compile(r"""^cd\s+("[^"]+"|'[^']+'|[^\s;&|]+)\s*&&\s*""")
# a git command that names its folder: the folder is the root of the work of the command
GIT_FOLDER = re.compile(r"""^git\s+-C\s+("[^"]+"|'[^']+'|[^\s;&|]+)\s+""")


def work_root(command):
    """The root of the main repository or of a worktree that a command works in, and the command without the part
    that names that root. The root comes from a leading change of the folder or from the folder option of a git
    command, else from the first absolute path of the command that lies in a root. None when the command names no
    root."""
    for pattern, start in ((CHANGE_FOLDER, ""), (GIT_FOLDER, "git ")):
        match = pattern.match(command)
        if not match:
            continue
        folder = native(match.group(1).strip("\"'"))
        root = setup_root(os.path.join(ROOT, folder))
        if root is not None and os.path.normcase(os.path.abspath(os.path.join(ROOT, folder))) == os.path.normcase(str(root)):
            return root, start + command[match.end() :]
        break
    for match in ABSOLUTE.finditer(command):
        token = match.group(1).rstrip(".,:")
        if is_path(token) and token not in ALLOWED_DEVICES:
            root = setup_root(native(token))
            if root is not None:
                return root, command
    return None, command


ANSWER = re.compile(r"(?:^|\s)--answer(?:\s|=|$)")
CONFIRMED = re.compile(r"--confirmed(?![\w-])")
APPROVAL = re.compile(r"-m\s+tools\.approve\b")
# the variable of a tool commit in each form: VAR=1 cmd, export VAR, set VAR, $env:VAR, also inside quotes
TOOL_COMMIT_NAME = re.compile(rf"(?<!\w){re.escape(TOOL_COMMIT)}(?!\w)", re.IGNORECASE)
# the values of the binding `confirm_step_close`; the guard below acts the same for each of them
CONFIRM_STEP_CLOSE = ("prompt", "agent")


def answer_chain(command):
    """Whether a command holds `--answer` and a second command. A leading change into a folder is no second command."""
    plain = re.sub(r""""(?:\\.|[^"\\])*"|'[^']*'""", '""', command.strip())
    if not ANSWER.search(plain):
        return False
    plain = re.sub(r"\d*>&\d+", " ", plain)
    if plain.startswith("(") and plain.endswith(")"):
        plain = plain[1:-1].strip()
    plain = re.sub(r"""^cd\s+[^\s;&|]+\s*&&\s*""", "", plain)
    return any(operator in plain for operator in (";", "&", "|", "\n", "`", "$("))


def answer_refusal(agent, command):
    """The refusal of a command that passes an answer of the user, or None. A command with `--answer` runs alone, so
    the prompt shows only the user key. Only the main session passes `--confirmed`, the yes of the user in the chat;
    the flag counts also inside quotes, so no shell form hides it. Only the main session runs an approval with an
    answer. An agent never names the variable of a tool commit, in no form. The rules hold for each value of
    `confirm_step_close`."""
    if answer_chain(command):
        return (
            "A command with --answer runs alone, so the question of the user key stands alone in the prompt."
            " Only a leading cd <folder> && may stand before it. Run each other command in its own call"
        )
    if agent and CONFIRMED.search(command):
        return f"The agent {agent} never passes --confirmed. Only the main session passes the yes of the user"
    if agent and APPROVAL.search(command) and ANSWER.search(command):
        return f"The agent {agent} never runs an approval. Only the main session passes the answer of the user"
    if agent and TOOL_COMMIT_NAME.search(command):
        return (
            f"The agent {agent} never names the variable {TOOL_COMMIT}. The tool of the file makes the commit;"
            " commit the other files and report the file"
        )
    return None


def delegate(root, args, data):
    """Runs the guard of another root with the same hook input and returns its exit code."""
    result = subprocess.run(
        [sys.executable, "-m", "tools.agent_guard", *args],
        cwd=root,
        input=json.dumps(data).encode("utf-8"),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    sys.stdout.write(result.stdout.decode("utf-8", errors="replace"))
    sys.stderr.write(result.stderr.decode("utf-8", errors="replace"))
    return result.returncode


def allows(item, command):
    """Whether an item of `bash_allow` allows a command: the command starts with the item, or for an item whose last
    word holds `*`, the command starts with the words before it and each further word matches that glob."""
    start, _, glob = item.rpartition(" ")
    if "*" not in glob:
        return command == item or command.startswith(item + " ")
    words = command[len(start) :].split() if command.startswith(start + " ") else []
    return bool(words) and all(fnmatch.fnmatchcase(word.strip("\"'"), glob) for word in words)


def allowed_refusal(agent, meta, command):
    """The refusal of a command that the list `bash_allow` of an agent definition does not allow, or None."""
    allowed = meta.get("bash_allow")
    if not isinstance(allowed, list):
        return None
    prefix = any(allows(item, command) for item in allowed)
    if not prefix or any(operator in command for operator in SHELL_OPERATORS):
        return f"The agent {agent} runs only one command that starts with: {', '.join(allowed)}"
    return None


def bash_refusal(agent, command):
    """The refusal of the guard for a shell command of an agent in this root, or None. A test run that names a plan
    worktree with `--worktree` stays inside the repository, so the guard allows it like each other test run."""
    command = command.strip()
    outside = outside_paths(command)
    if outside:
        return f"The agent {agent} works only inside the repository: {', '.join(outside)}"
    path = ROOT / ".agents" / "source" / "agents" / f"{agent}.md"
    if not path.exists():
        return None
    return allowed_refusal(agent, read_meta(read(path), f".agents/source/agents/{agent}.md"), command)


# (title, agent or None for the main session, command, refused for `prompt` and for `agent`)
ANSWER_CASES = [
    ("a step close alone", None, "python -m tools.step_close close S01 --answer yes", {"prompt": False, "agent": False}),
    ("a step close after a change of the folder", None, "cd .worktrees/sample && python -m tools.step_close close S01 --answer yes", {"prompt": False, "agent": False}),
    ("a step close with a second command", None, "python -m tools.step_close close S01 --answer yes && git status", {"prompt": True, "agent": True}),
    ("a step close after a second command", None, "git status; python -m tools.step_close close S01-fix --answer yes", {"prompt": True, "agent": True}),
    ("a step close with the answer no", None, "python -m tools.step_close close S01 --answer no && git status", {"prompt": True, "agent": True}),
    ("an approval with a second command", None, "python -m tools.approve sample S01 --answer yes && git status", {"prompt": True, "agent": True}),
    ("an approved edit alone", None, 'python -m tools.approve M001-P002 edit --answer "the check cannot pass"', {"prompt": False, "agent": False}),
    ("an approved edit with a second command", None, 'python -m tools.approve M001 edit --answer "new check" && git status', {"prompt": True, "agent": True}),
    ("an approved edit of a subagent", "implementor", 'python -m tools.approve M001-P002 edit --answer "the check cannot pass"', {"prompt": True, "agent": True}),
    ("a step text with a second command", None, 'git status && python -m tools.step_close set-text S01 "new text" --answer yes', {"prompt": True, "agent": True}),
    ("a step close and an approval", None, "python -m tools.step_close close S01 --answer yes && python -m tools.approve sample S01 --answer yes", {"prompt": True, "agent": True}),
    ("a step close in a substitution", None, "echo $(python -m tools.step_close close S01 --answer yes)", {"prompt": True, "agent": True}),
    ("a command without an answer", None, "git status && git log", {"prompt": False, "agent": False}),
    ("a confirmed step close of the main session", None, "python -m tools.step_close close S01 --confirmed", {"prompt": False, "agent": False}),
    ("a confirmed step close of a subagent", "implementor", "python -m tools.step_close close S03 --confirmed", {"prompt": True, "agent": True}),
    ("a confirmed step close of a subagent in a folder", "implementor", "cd .worktrees/sample && python -m tools.step_close close S03 --confirmed", {"prompt": True, "agent": True}),
    ("a quoted confirmed flag of a subagent", "reviewer", 'python -m tools.step_close close S03 "--confirmed"', {"prompt": True, "agent": True}),
    ("a step close without the flag of a subagent", "implementor", "python -m tools.step_close close S03", {"prompt": False, "agent": False}),
    ("a tool commit variable of a subagent", "implementor", f"{TOOL_COMMIT}=1 git commit -m x", {"prompt": True, "agent": True}),
    ("an exported tool commit variable of a subagent", "implementor", f"export {TOOL_COMMIT}=1 && git commit -m x", {"prompt": True, "agent": True}),
    ("a quoted tool commit variable of a subagent", "reviewer", f'env "{TOOL_COMMIT}=1" git commit -m x', {"prompt": True, "agent": True}),
    ("a set tool commit variable of a subagent", "implementor", f"set {TOOL_COMMIT}=1 && git commit -m x", {"prompt": True, "agent": True}),
    ("a PowerShell tool commit variable of a subagent", "implementor", f'$env:{TOOL_COMMIT}="1"; git commit -m x', {"prompt": True, "agent": True}),
    ("a tool commit variable of the main session", None, f"{TOOL_COMMIT}=1 git commit -m x", {"prompt": False, "agent": False}),
]


def selftest():
    """Checks the answer rules; the guard reads no binding, so each case holds the same result for both values."""
    errors = []
    for title, agent, command, wanted in ANSWER_CASES:
        for confirm, refused in wanted.items():
            if (answer_refusal(agent, command) is not None) != refused:
                errors.append(f"{title}, confirm_step_close = {confirm}: refused {not refused}, expected {refused}")
    meta = read_meta(read(ROOT / ".agents/source/agents/reviewer.md"), "reviewer.md")
    commands = [
        ("Get-Content docs/rulesets/REVIEW_RULES.md", False),
        ("cat docs/rulesets/REVIEW_RULES.md", False),
        ("rg --files", False),
        ("python -m tools.memory_index show", False),
        ("python -m tools.test", True),
        ("python -m tools.setup", True),
        ("Set-Content docs/rulesets/REVIEW_RULES.md changed", True),
        ("Get-Content docs/rulesets/REVIEW_RULES.md; Remove-Item docs/rulesets/REVIEW_RULES.md", True),
    ]
    for command, refused in commands:
        if (allowed_refusal("reviewer", meta, command) is not None) != refused:
            errors.append(f"reviewer command {command}: refused {not refused}, expected {refused}")
    if errors:
        fail("agent_guard selftest failed:\n" + "\n".join(errors))
    print(f"agent_guard selftest passed: {len(ANSWER_CASES)} answer commands with both confirmation settings, {len(commands)} reviewer commands")


def run(args):
    if args == ["selftest"]:
        return selftest()
    if len(args) not in (1, 2) or args[-1] not in ("bash", "edit"):
        fail("usage: python -m tools.agent_guard [<agent>] <bash|edit> | selftest")
    data = hook_input()
    tool_type = args[-1]
    agent = args[0] if len(args) == 2 else data.get("agent_type")
    command = str((data.get("tool_input") or data.get("args") or {}).get("command", "")).strip()
    refusal = answer_refusal(agent, command) if tool_type == "bash" else None
    if refusal:
        print(refusal, file=sys.stderr)
        return 2
    if not agent:
        return 0
    paths = []
    if tool_type == "bash":
        root, command = work_root(command)
        if root is not None and root != ROOT.resolve() and data.get("agent_id"):
            return delegate(root, args, data)
        outside = outside_paths(command)
        if outside:
            print(f"The agent {agent} works only inside the repository: {', '.join(outside)}", file=sys.stderr)
            return 2
        if WAIT_LOOP.search(command):
            print(
                f"The agent {agent} never waits in a shell loop. Run the build or the test in the foreground with the"
                " longest timeout",
                file=sys.stderr,
            )
            return 2
    else:
        code, paths = split_hook("agent_guard", args, data)
        if code:
            return code
    path = ROOT / ".agents" / "source" / "agents" / f"{agent}.md"
    if not path.exists():
        return 0
    meta = read_meta(read(path), f".agents/source/agents/{agent}.md")
    if tool_type == "bash":
        refusal = allowed_refusal(agent, meta, command)
        if refusal:
            print(refusal, file=sys.stderr)
            return 2
    else:
        allowed = meta.get("edit_allow")
        if isinstance(allowed, list):
            for name, _ in paths:
                if not any_match(name, allowed):
                    print(f"The agent {agent} edits only files that match: {', '.join(allowed)}", file=sys.stderr)
                    return 2
    return 0


if __name__ == "__main__":
    main(run)
