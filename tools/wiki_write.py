import fnmatch
import os
import re
import subprocess
import sys
import tomllib

from tools import _lib
from tools._lib import (
    DOCS,
    PROJECT_FILE,
    ROOT,
    TOOL_COMMIT,
    WIKI_FOLDER,
    WIKI_OFF,
    WIKI_PLACE,
    Fail,
    Problems,
    active_plan,
    active_plans,
    ask,
    commit,
    dirty_files,
    fail,
    find_milestone,
    git,
    git_dir,
    git_ok,
    glob_match,
    hook_input,
    hook_paths,
    in_worktree,
    main,
    merging,
    open_milestone,
    plan_diff,
    read,
    require_branch,
    require_main,
    setup_root,
    take_option,
    today,
    tool,
    unclean,
    wiki_off,
    wiki_path,
    write,
    write_bytes,
)
from tools.build_wiki_bundle import LIBRARIES, stale

USAGE = """usage: python -m tools.wiki_write open <update|rewrite|repair|review> [--answer <yes|no>] | close | off [--answer <yes|no>] | state | read | selftest
  open update    the wiki update of a plan close, in the worktree of a plan without an open step. It prints each
                 stale citation with its page and line, and the new path of a renamed file
  open rewrite   Full rewrite in the main repository, with the answer of the user
  open repair    the removal or replacement of stale citations in the main repository without an active plan,
                 with the answer of the user
  open review    read only, for the milestone review in the main repository without an active plan. It holds
                 until the next commit. Before the milestone is ready for its close it needs the answer of the user
  close          ends the window after the commit of the pages
  off            tags the pages, restores the starter wiki and binds wiki = "off", with the answer of the user
  state          prints unguarded, closed or the open window
  read           hook entry that refuses a read of docs/wiki outside a window"""
WINDOW = "setup-wiki-window"
WRITE = ("update", "rewrite", "repair")
WINDOW_TYPES = (*WRITE, "review")
UNGUARDED = "unguarded"
CLOSED = "closed"
WIKI = DOCS / "wiki"
PLAN = "docs/WIKI_PLAN.md"
STARTER = "tools/wiki/starter/"
VIEWER = {"index.html", "assets/offline.js", "assets/theme.css", *(f"assets/{name}" for name in LIBRARIES)}
TAG = "wiki/"
SUBJECT = "Wiki switched off: "
WRITE_MESSAGE = f"Write protected. A wiki page changes only in a wiki window: {WIKI_PLACE}, or Full rewrite of wiki-write."
REPAIR_HINT = "Without an active plan, python -m tools.wiki_write open repair opens the pages for the repair of a stale citation, with the answer of the user (D2455)."
READ_MESSAGE = "The wiki is output for people. Read the code, the design and the rules. A wiki task opens the window with python -m tools.wiki_write (D2449)."
BINDING = re.compile(r"^wiki[ \t]*=.*$", re.M)
IGNORE = "docs/.ignore"
IGNORE_LINE = "/wiki/"
SEARCH_GLOBS = {"Grep": "glob", "Glob": "pattern"}


def guarded():
    return git_ok("cat-file", "-e", "HEAD:tools/project.toml")


def open_steps():
    plan = active_plan()
    if not in_worktree() or not plan:
        return None
    planned = {step["Step"] for step in plan["steps"]}
    return [step for step in _lib.open_steps(plan, find_milestone(plan["meta"]["milestone"]), Problems(plan)) if step in planned]


def step_open():
    try:
        return bool(open_steps())
    except Fail:
        return False


def repairable():
    try:
        return guarded() and not in_worktree() and not active_plans()
    except Fail:
        return False


def renames(base):
    options = ["-M", "--name-status", "--diff-filter=RD"]
    text = plan_diff(base, options) if base else git("diff", *options, "HEAD")
    return [(parts[1], parts[2] if len(parts) > 2 else None) for parts in (line.split("\t") for line in text.splitlines()) if len(parts) > 1]


def moved(token, pairs):
    name = token.removeprefix("./").rstrip("/")
    found = set()
    for old, new in pairs:
        if old == name or old.endswith("/" + name):
            found.add(new)
        elif new:
            before, after = old.split("/"), new.split("/")
            while before and after and before[-1] == after[-1]:
                before.pop()
                after.pop()
            if "/".join(before) == name and after:
                found.add("/".join(after))
    return found.pop() if len(found) == 1 else None


def stale_lines(base=None):
    found = stale()
    pairs = renames(base) if found else []
    lines = []
    for line in found:
        path = re.search(r": the path (\S+) does not exist", line)
        new = moved(path[1], pairs) if path else None
        lines.append(line + (f", now {new}" if new and (ROOT / new).exists() else ""))
    return lines


def condition(window_type):
    if window_type == "update":
        steps = open_steps()
        if steps is None:
            return "the wiki update runs in the worktree of an active plan"
        return f"the wiki update belongs to the plan close, open steps: {' '.join(steps)}" if steps else None
    if in_worktree():
        return f"a {window_type} window opens in the main repository"
    if window_type == "repair" and active_plans():
        return "a plan is active: the wiki update of its plan close repairs the stale citations"
    if window_type == "review" and active_plans():
        return "a plan is active: its plan review reads the wiki inside the window of its wiki update"
    if window_type == "review" and not open_milestone():
        return "no open milestone: the review window belongs to the milestone review"
    return None


def ready(milestone):
    """Whether the milestone waits for its close, so the milestone review is its next task."""
    return not milestone["bugs"] and all(row["State"] in ("done", "dropped") for row in milestone["features"])


def stored():
    """The type of the stored window and the commit that a review window holds for."""
    path = git_dir() / WINDOW
    return (read(path).split() + ["", ""])[:2] if path.is_file() else ["", ""]


def state():
    if not guarded():
        return UNGUARDED
    window_type, revision = stored()
    try:
        if window_type not in WINDOW_TYPES or condition(window_type) or (window_type == "review" and revision != git("rev-parse", "HEAD")):
            return CLOSED
    except Fail:
        return CLOSED
    return window_type


def status_line():
    """The line of an open window for the status, so a session that ended inside a window leaves no silent one."""
    found = state()
    return f"wiki window open: {found}. End it with python -m tools.wiki_write close" if found in WINDOW_TYPES else None


def require_closed():
    line = status_line()
    if line:
        fail(line)


def state_of(root):
    if root == ROOT.resolve():
        return state()
    result = subprocess.run([sys.executable, "-m", "tools.wiki_write", "state"], cwd=root, capture_output=True, encoding="utf-8", errors="replace")
    return result.stdout.strip() if result.returncode == 0 else CLOSED


def refusal(name, access):
    path = os.path.realpath(os.path.join(ROOT, name))
    root = setup_root(path) or ROOT.resolve()
    try:
        relative = os.path.relpath(path, root).replace("\\", "/")
    except ValueError:
        return None
    if not wiki_path(relative):
        return None
    found = state_of(root)
    if found == UNGUARDED or found in WRITE or (access == "read" and found == "review"):
        return None
    return READ_MESSAGE if access == "read" else WRITE_MESSAGE


def commit_errors():
    if os.environ.get(TOOL_COMMIT) or merging():
        return []
    names = [name for name in git("diff", "--cached", "--name-only").splitlines() if wiki_path(name)]
    if not names or state() in (UNGUARDED, *WRITE):
        return []
    return [f"a commit changes {WIKI_FOLDER} only in a wiki window ({' '.join(names)}): unstage the pages, {WIKI_PLACE}"]


def open_window(window_type, answer):
    if not guarded():
        print("no wiki window: the project is not initialized, so each write passes")
        return
    if window_type != "rewrite" and wiki_off():
        print(WIKI_OFF)
        return
    error = condition(window_type)
    if error:
        fail(error)
    lines = []
    if window_type == "update":
        from tools.approve import created_commit

        lines = stale_lines(created_commit(active_plan()))
    if window_type == "repair":
        lines = stale_lines()
        if not lines:
            fail("no stale citation: the repair window opens only for a page that cites a removed path or name")
        if not ask(f"Repair of {len(lines)} stale citations of the wiki: open docs/wiki for their removal or replacement?", answer):
            fail("the wiki window stays closed")
    if window_type == "rewrite" and not ask("Full rewrite of the wiki: open docs/wiki for writes?", answer):
        fail("the wiki window stays closed")
    if window_type == "review" and not ready(open_milestone()) and not ask("The milestone is not ready for its close. Milestone review on request of the user: open docs/wiki for reads?", answer):
        fail("the wiki window stays closed")
    write(git_dir() / WINDOW, f"{window_type} {git('rev-parse', 'HEAD')}\n")
    print(f"wiki window open: {window_type}. End it with python -m tools.wiki_write close")
    if lines:
        print(f"stale citations, remove or replace each one: {len(lines)}\n" + "\n".join(lines))


def close_window():
    changed = [name for name in dirty_files() if wiki_path(name)]
    if changed:
        fail("commit the pages before the close of the wiki window: " + " ".join(changed))
    (git_dir() / WINDOW).unlink(missing_ok=True)
    print("wiki window closed")


def starter():
    folder = ROOT / STARTER
    return {path.relative_to(folder).as_posix(): path.read_bytes() for path in sorted(folder.rglob("*")) if path.is_file()} if folder.is_dir() else {}


def starter_name(name):
    if name == PLAN:
        return STARTER + "WIKI_PLAN.md"
    if wiki_path(name) and name.removeprefix(WIKI_FOLDER + "/") not in VIEWER:
        return STARTER + name.removeprefix("docs/")
    return None


def project_pages():
    names = git("ls-files", "-z", "--", WIKI_FOLDER).split("\0")
    return sorted(name for name in names if name and name.removeprefix(WIKI_FOLDER + "/") not in VIEWER)


def bound_off(text):
    old = tomllib.loads(text)
    if old.get("wiki") == "off":
        return text
    line = 'wiki = "off"'
    table = re.search(r"^\[", text, re.M)
    head, rest = (text[: table.start()], text[table.start() :]) if table else (text, "")
    if BINDING.search(head):
        head = BINDING.sub(line, head, count=1)
    else:
        head += ("" if not head or head.endswith("\n") else "\n") + line + "\n"
    if tomllib.loads(head + rest) != {**old, "wiki": "off"}:
        fail('tools/project.toml: cannot bind wiki = "off", add the top-level line by hand and run the command again')
    return head + rest


def tag_name():
    found = git("tag", "--points-at", "HEAD", "--list", TAG + "*").splitlines()
    if found:
        return found[0]
    name, number = TAG + today(), 1
    while git_ok("rev-parse", "-q", "--verify", f"refs/tags/{name}"):
        number += 1
        name = f"{TAG}{today()}-{number}"
    git("tag", name)
    return name


def off(answer):
    require_main()
    if not guarded():
        fail("not initialized, run project-init")
    if active_plans():
        fail("a plan is active, close it before the switch")
    require_branch()
    files = starter()
    if not files:
        fail(f"{STARTER} is missing, update the setup")
    wanted = {"docs/" + name: data for name, data in files.items()}
    bindings = read(PROJECT_FILE)
    current = {name: (ROOT / name).read_bytes() for name in [*project_pages(), PLAN] if (ROOT / name).is_file()}
    done = current == wanted and bound_off(bindings) == bindings
    if done and not [name for name in dirty_files() if wiki_path(name) or name in (PLAN, "tools/project.toml")]:
        print(f"wiki off: {WIKI_FOLDER} holds the starter state")
        return
    if not done:
        if dirty_files():
            fail(unclean())
        if not ask(f"Switch the wiki off? A tag keeps the pages, and {WIKI_FOLDER} and the page plan return to the starter state.", answer):
            fail("the wiki stays as it is")
    name = tag_name()
    if not done:
        for page in project_pages():
            (ROOT / page).unlink()
        for folder in sorted((path for path in WIKI.rglob("*") if path.is_dir()), reverse=True):
            if not any(folder.iterdir()):
                folder.rmdir()
        for target, data in wanted.items():
            write_bytes(ROOT / target, data)
        write(PROJECT_FILE, bound_off(bindings))
    (git_dir() / WINDOW).unlink(missing_ok=True)
    code, output = tool("build_wiki_bundle")
    if code != 0:
        fail(f"python -m tools.build_wiki_bundle failed:\n{output}")
    commit(SUBJECT + name, [WIKI, ROOT / PLAN, PROJECT_FILE])
    print(f"{SUBJECT}{name}\nThe tag {name} holds the pages. Only Full rewrite of wiki-write switches the wiki on")


def braces(pattern):
    """Each pattern that the alternatives in braces of a glob stand for."""
    found = re.search(r"\{([^{}]*)\}", pattern)
    if not found:
        return [pattern]
    return [variant for part in found[1].split(",") for variant in braces(pattern[:found.start()] + part + pattern[found.end():])]


def folder_match(below, pattern):
    """Whether a glob of a search selects the folder itself, by its path or, without a slash, by its name. The search
    program then reads the folder in spite of the ignore file."""
    path, pattern = below.lower(), pattern.lower()
    return (glob_match(path, pattern) or fnmatch.fnmatchcase(path, pattern)
            or "/" not in pattern and fnmatch.fnmatchcase(path.rpartition("/")[2], pattern))


def search_names(data):
    """The folders that the glob of a search call names: the fixed start of each pattern, and the wiki folder when a
    pattern matches it below the search root. The ignore file keeps the folder out of each other search above it."""
    values = data.get("tool_input") or {}
    text = values.get(SEARCH_GLOBS.get(data.get("tool_name"), ""))
    if not isinstance(text, str):
        return []
    path = values.get("path")
    base = os.path.abspath(os.path.join(data.get("cwd") or ROOT, path if isinstance(path, str) else ""))
    wiki = os.path.join(setup_root(base) or ROOT.resolve(), WIKI_FOLDER)
    try:
        below = os.path.relpath(wiki, base).replace("\\", "/")
    except ValueError:
        below = ".."
    names = []
    for pattern in re.split(r"[\s,]+(?![^{]*\})", text.replace("\\", "/")):
        if not pattern or pattern.startswith("!"):
            continue
        fixed = re.split(r"[*?\[{]", pattern, maxsplit=1)[0]
        names.append(os.path.join(base, fixed if fixed == pattern else fixed.rpartition("/")[0]))
        if not below.startswith("..") and any(folder_match(below, variant) for variant in braces(pattern.removeprefix("/"))):
            names.append(wiki)
    return names


def ignore_errors():
    """The error of a missing ignore line: without it a search above the wiki folder returns the text of its pages."""
    path = ROOT / IGNORE
    if not guarded() or not WIKI.is_dir() or (path.is_file() and IGNORE_LINE in read(path).split("\n")):
        return []
    return [f"{IGNORE} must hold the line {IGNORE_LINE}: it keeps {WIKI_FOLDER} out of each search above it (D2452)"]


def read_hook():
    data = hook_input()
    refused = [name for name in [*(name for name, _ in hook_paths([], data)), *search_names(data)] if refusal(name, "read")]
    if refused:
        print(f"{' '.join(refused)}: {READ_MESSAGE}", file=sys.stderr)
        return 2
    return 0


def run(args):
    if args == ["selftest"]:
        from tools.wiki_write_test import selftest

        return selftest()
    answer = take_option(args, "--answer")
    if len(args) == 2 and args[0] == "open" and args[1] in WINDOW_TYPES:
        return open_window(args[1], answer)
    if args == ["close"]:
        return close_window()
    if args == ["off"]:
        return off(answer)
    if args == ["state"]:
        print(state())
        return 0
    if args == ["read"]:
        return read_hook()
    fail(USAGE)


if __name__ == "__main__":
    main(run)
