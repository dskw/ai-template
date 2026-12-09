import hashlib
import os
import stat
import subprocess
import sys

from tools._lib import ROOT, fail, git, git_dir, git_ok, main, read, run as shell, tool, write

HOOK = "#!/bin/sh\nexec python -m tools.check --staged\n"
# git keeps the wiki bundle out of version control; these hooks write it after each change of the work tree
BUNDLE_LINE = "[ -f tools/build_wiki_bundle.py ] && python -m tools.build_wiki_bundle >/dev/null"
BUNDLE_HOOKS = ("post-checkout", "post-merge", "post-commit")


def step(text):
    print(f"setup: {text}")


def add_hook_line(path, line):
    """Adds a line to a Git hook and keeps its other lines, for example those of another tool."""
    text = read(path) if path.exists() else "#!/bin/sh\n"
    if line not in text.splitlines():
        write(path, text.rstrip("\n") + "\n" + line + "\n")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def run(args):
    if args:
        fail("usage: python -m tools.setup")
    if not git_ok("rev-parse", "--is-inside-work-tree"):
        if not git_ok("init", "-b", "main"):
            git("init")
            git("symbolic-ref", "HEAD", "refs/heads/main")
        step("created the Git repository with the branch main")
    code, output = shell([sys.executable, "-m", "pip", "install", "--quiet", "-r", "tools/requirements.txt"])
    if code != 0:
        fail(f"pip install failed:\n{output}")
    code, output = shell("vale --version")
    if code != 0:
        fail(f"Vale does not run:\n{output}")
    step(f"Python dependencies and {output.strip().splitlines()[-1]} are installed")
    hook = git_dir() / "hooks" / "pre-commit"
    hook.parent.mkdir(parents=True, exist_ok=True)
    with open(hook, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(HOOK)
    hook.chmod(hook.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    step("installed the Git pre-commit hook")
    for name in BUNDLE_HOOKS:
        add_hook_line(hook.parent / name, BUNDLE_LINE)
    step(f"the Git hooks {', '.join(BUNDLE_HOOKS)} write the wiki bundle")
    if os.name == "nt" and os.environ.get("PYTHONUTF8") != "1":
        subprocess.run(["setx", "PYTHONUTF8", "1"], capture_output=True, check=False)
        step("set PYTHONUTF8=1 for the user, open a new terminal to use it")
    marker = git_dir() / "setup-gitattributes"
    digest = hashlib.sha256((ROOT / ".gitattributes").read_bytes()).hexdigest()
    if not marker.exists() or marker.read_text(encoding="utf-8") != digest:
        git("add", "--renormalize", ".")
        marker.write_text(digest, encoding="utf-8")
        step("normalized the line endings of the tracked files")
    for name in ("build_wiki_bundle", "provider"):
        code, output = tool(name)
        if code != 0:
            fail(f"python -m tools.{name} failed:\n{output}")
        step(output.strip().splitlines()[-1])
    step("Codex: trust this project, then approve the hooks in /hooks")
    step("Kilo: keep the Claude Code compatibility off")
    step("Antigravity: open this folder as the workspace, then check the hooks in /hooks")
    step("done. Run the project-init skill when tools/project.toml does not exist")


if __name__ == "__main__":
    main(run)
