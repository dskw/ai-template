import hashlib
import os
import re
import shutil
import stat
import subprocess
import sys

from tools._lib import PROJECT_FILE, ROOT, fail, git, git_dir, git_ok, load_project, main, run as shell, tool, write
from tools.providers import pi
from tools.setup_archive import LOCK

HOOK = "exec python -m tools.check --staged"
GROWTH_HOOK = 'if test -f tools/setup_growth.py; then python -m tools.check --commit-message "$1"; fi'
# git keeps the wiki bundle out of version control; these hooks write it after each change of the work tree
BUNDLE_LINE = "if test -f tools/build_wiki_bundle.py; then python -m tools.build_wiki_bundle >/dev/null; fi"
OLD_BUNDLE_LINE = b"[ -f tools/build_wiki_bundle.py ] && python -m tools.build_wiki_bundle >/dev/null"
BUNDLE_HOOKS = ("post-checkout", "post-merge", "post-commit")


def step(text):
    print(f"setup: {text}")


def template_checkout():
    return (ROOT / "tools/setup_growth.py").is_file() and not PROJECT_FILE.exists() and not (ROOT / LOCK).exists()


# the program of each provider, and the least version that a fact of docs/PROVIDERS.md needs
PROGRAMS = {"claude": "claude", "codex": "codex", "antigravity": "agy", "pi": "pi"}
MINIMUMS = {"claude": ((2, 1, 292), "the effort of an agent start")}


def version_line(provider, output, minimums=None):
    """The line on the installed version of a provider, a warning below its minimum, or None without a version."""
    match = re.search(r"(\d+)\.(\d+)\.(\d+)", output or "")
    if not match:
        return None
    found, least = tuple(int(part) for part in match.groups()), (MINIMUMS if minimums is None else minimums).get(provider)
    name = ".".join(match.groups())
    if least and found < least[0]:
        return f"warning: {provider} {name} is below {'.'.join(str(part) for part in least[0])}, which {least[1]} needs"
    return f"{provider} {name}"


def selftest():
    from tools.environment_test import selftest as environment_test

    environment_test()
    least = {"sample": ((2, 1, 292), "the effort of an agent start")}
    cases = [
        ("a version below the minimum warns", (version_line("sample", "2.1.201 (Sample)", least) or "").startswith("warning: sample 2.1.201 is below 2.1.292")),
        ("a version at the minimum passes", version_line("sample", "2.1.292", least) == "sample 2.1.292"),
        ("a later minor version passes", version_line("sample", "v2.2.0", least) == "sample 2.2.0"),
        ("a provider without a minimum prints its version", version_line("other", "other 0.4.1", least) == "other 0.4.1"),
        ("an output without a version gives no line", version_line("sample", "not found", least) is None),
    ]
    failures = [title for title, passed in cases if not passed]
    if failures:
        fail("setup selftest failed:\n" + "\n".join(failures))
    print(f"setup selftest passed: {len(cases)} checks")


def run(args):
    if args == ["selftest"]:
        return selftest()
    if args[:1] in (["inventory"], ["restore"]):
        from tools.environment import run as environment
        return environment(args)
    if args not in ([], ["hooks"]):
        fail("usage: python -m tools.setup [hooks | inventory ROOT [--program NAME] | restore [NAME ...] [--verify DIGEST | --apply DIGEST] | selftest]")
    if args == ["hooks"]:
        return install_hooks()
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
    install_hooks()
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
        step(output.strip())
    for provider, program in PROGRAMS.items():
        found = shutil.which(program)
        line = version_line(provider, shell([found, "--version"])[1]) if found else None
        if line:
            step(line)
    step("Codex: verify the effective configuration under the signed-in OS user; a sandbox account can load separate state")
    step("Codex: inspect project settings in /status and trust the generated definitions in /hooks in that native session")
    step("Pi: start the portable launcher and check the trusted project extension")
    step("Pi: the session needs the runtime extensions " + ", ".join(pi.REQUIRED_RUNTIME_EXTENSIONS))
    step("Antigravity: open this folder as the workspace, then check the hooks in /hooks")
    if not PROJECT_FILE.exists():
        step("done. Run the project-init skill")
    elif load_project().get("environment"):
        step("review the approved requirements with python -m tools.setup restore before applying them")


def install_hooks():
    folder = git_dir() / "hooks"
    if git("config", "--get", "core.hooksPath", check=False):
        fail("core.hooksPath is configured; install the setup hooks in that directory explicitly")
    hooks = {folder / name: BUNDLE_LINE for name in BUNDLE_HOOKS}
    hooks[folder / "pre-commit"] = HOOK
    if template_checkout():
        hooks[folder / "commit-msg"] = GROWTH_HOOK
    install = set()
    for path, line in hooks.items():
        if path.resolve() != path or path.is_symlink() or os.path.lexists(path.with_suffix(".tmp")):
            fail(f"unsafe hook path or temporary file for {path}")
        lines = path.read_bytes().splitlines() if path.is_file() else []
        if not path.exists() or (line == BUNDLE_LINE and lines == [b"#!/bin/sh", OLD_BUNDLE_LINE]):
            install.add(path)
        elif line.encode() not in lines and not (line == BUNDLE_LINE and OLD_BUNDLE_LINE in lines):
            fail(f"preserve the existing {path.name} hook and integrate this check after review: {line}")
    for path, line in hooks.items():
        if path in install:
            write(path, f"#!/bin/sh\n{line}\n")
        path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    step("installed the Git pre-commit hook")
    if template_checkout():
        step("installed the template growth hook")
    step(f"the Git hooks {', '.join(BUNDLE_HOOKS)} write the wiki bundle")


if __name__ == "__main__":
    main(run)
