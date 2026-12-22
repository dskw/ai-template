import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path, PureWindowsPath

from tools._lib import MILESTONES, ROOT, fail, load_project, run as shell

COMMANDS = ("probe", "verify", "install")
PROGRAM = re.compile(r"[a-zA-Z0-9_][a-zA-Z0-9_.+-]{0,127}")
EVIDENCE = re.compile(
    r"mcp|provider|sdk|plugin|prototype|eval|export|build|deploy|test|spec|browser|playwright|webdriver|"
    r"settings|manifest|package|requirements|project|\.lock$|\.toml$|\.ya?ml$|\.sh$|\.ps1$|\.bat$|\.cmd$", re.I,
)
HINT_FOLDERS = {"prototype", "prototypes", "eval", "evaluation", "tools", "scripts", "plugins", "addons", "mcp", "sdk"}
SKIP_FOLDERS = {".git", ".worktrees", "node_modules", ".venv", "venv", "__pycache__", "build", "dist", "target", "tmp", ".cache", ".godot", "vendor"}


def inventory(root, programs):
    if not root.is_dir() or any(not PROGRAM.fullmatch(name) for name in programs):
        fail("Supply a project directory and bare program names")
    paths = []
    hints = {}
    for folder, dirs, names in os.walk(root, onerror=lambda _: fail("Cannot read the complete inventory")):
        base = Path(folder)
        dirs[:] = [name for name in dirs if name.lower() not in SKIP_FOLDERS
                   and not (base / name).is_symlink() and (base / name).resolve() == (base / name).absolute()]
        parts = base.relative_to(root).parts
        hint = next(("/".join(parts[:i + 1]) for i, part in enumerate(parts) if part.lower() in HINT_FOLDERS), None)
        for name in names:
            path = base / name
            if path.is_symlink():
                continue
            if EVIDENCE.search(name) or name.lower() == "skill.md":
                paths.append(path.relative_to(root).as_posix())
            elif hint:
                hints[hint] = hint + "/" if hint in hints else path.relative_to(root).as_posix()
    paths.extend(hints.values())
    return {"evidence": sorted(paths), "programs": {name: bool(shutil.which(name)) for name in programs}}


def portable(value):
    return (isinstance(value, str) and 0 < len(value) <= 1024 and value.isprintable()
            and not PureWindowsPath(value).anchor and ".." not in PureWindowsPath(value).parts
            and not re.search(r"(?i)(?:^|=)(?:~|/|\\|[a-z]:)|(?:^--?|[?&])(?:token|secret|password|api[-_]?key)(?:=|$)|://[^/]*@", value))


def binding_errors(project):
    table = project.get("environment", {})
    if not isinstance(table, dict):
        return ["tools/project.toml: expected [environment.NAME] tables"]
    errors = []
    for name, row in table.items():
        if (not re.fullmatch("[a-z][a-z0-9_]{0,63}", name) or not isinstance(row, dict)
                or set(row) - {"version", *COMMANDS}
                or "version" in row and not (isinstance(row["version"], str) and PROGRAM.fullmatch(row["version"]))):
            errors.append("tools/project.toml: expected [environment.NAME] with probe, verify, an optional portable version string and optional install")
            continue
        for key in COMMANDS:
            if key == "install" and key not in row:
                continue
            args = row.get(key)
            if (not isinstance(args, list) or not 1 <= len(args) <= 64 or not all(map(portable, args))
                    or not (PROGRAM.fullmatch(args[0]) or key == "verify" and args[0] == "{tool}")
                    or any("{" in arg and not (arg.startswith("{root}/") or arg == "{version}" and "version" in row or key == "verify" and arg == "{tool}") for arg in args)
                    or key == "install" and "version" in row and "{version}" not in args
                    or key == "verify" and isinstance(row.get("probe"), list) and row["probe"]
                    and [row["probe"][0] if arg == "{tool}" else arg for arg in args] == row["probe"]):
                errors.append(f"tools/project.toml: environment.{name}.{key} needs a portable argument list under D2944")
    return errors


def inputs(names):
    project = load_project()
    errors = binding_errors(project)
    if errors:
        fail("\n".join(errors))
    table = project.get("environment", {})
    if set(names) - table.keys():
        fail("Unknown project requirement. Review tools/project.toml with project-update.")
    rows = {name: row for name, row in table.items() if not names or name in names}
    digest = hashlib.sha256(json.dumps(list(rows.items())).encode())
    for name, row in rows.items():
        variable = "SETUP_TOOL_" + name.upper()
        override = os.environ.get(variable, "")
        if override and not Path(override).is_absolute():
            fail(f"{variable} must name an absolute executable")
        digest.update(json.dumps([name, override]).encode())
        for key in COMMANDS:
            for arg in row.get(key, []):
                if arg.startswith("{root}/"):
                    path = (ROOT / arg[7:]).resolve()
                    if not path.is_relative_to(ROOT) or not path.is_file():
                        fail(f"{name}: expected an input file in this checkout")
                    digest.update(hashlib.sha256(path.read_bytes()).digest())
    return rows, digest.hexdigest()


def label(name, row):
    return " ".join([name, *filter(None, [row.get("version")])])


def restore(names, approval, install):
    rows, digest = inputs(names)
    if not approval:
        for name, row in rows.items():
            action = "install if missing" if "install" in row else "check only"
            print(f"{label(name, row)}: {action}. Review [environment.{name}] and its inputs.")
        if rows:
            print(f"Review digest: {digest}")
        return

    def invoke(key):
        if inputs(names)[1] != approval:
            fail("Environment inputs changed. Review the restore preview again.")
        program, *args = row[key]
        command = [tool if key == "probe" or program == "{tool}" else program]
        for arg in args:
            command.append({"{version}": row.get("version"), "{tool}": tool}.get(arg, arg.replace("{root}/", ROOT.as_posix() + "/")))
        try:
            return shell(command, cwd=folder, stdin=b"", timeout=600)
        except (OSError, subprocess.TimeoutExpired):
            fail(f"{name}: {key} unavailable or timed out. Check prerequisites and permissions.")

    def probe():
        if not shutil.which(tool):
            if override:
                fail(f"{name}: check the local path in {variable}")
            if any(arg.startswith("{root}/") for arg in row["probe"]):
                fail(f"{name}: probe prerequisite missing. Check PATH.")
            return False
        code, output = invoke("probe")
        if code == 3:
            return False
        if code or not output.strip():
            fail(f"{name}: unverified. Check the probe and permissions.")
        if output.strip() != row.get("version", output.strip()):
            fail(f"{name}: incompatible. Select version {row['version']} locally or review the choice with project-update.")
        return True

    if digest != approval:
        fail("Environment inputs changed. Review the restore preview again.")
    parent = MILESTONES / "tmp"
    parent.mkdir(parents=True, exist_ok=True)
    for name, row in rows.items():
        variable = "SETUP_TOOL_" + name.upper()
        override = os.environ.get(variable)
        tool = override or row["probe"][0]
        with tempfile.TemporaryDirectory(dir=parent) as folder:
            if not probe():
                if not install or "install" not in row:
                    fail(f"{name}: missing. Check the approved installation, PATH or {variable}.")
                if invoke("install")[0] or not probe():
                    fail(f"{name}: installation incomplete. Check prerequisites and permissions before resuming.")
            print(f"{label(name, row)}: installed")
            if invoke("verify")[0]:
                fail(f"{name}: functional check failed")
            print(f"{name}: verified")


def run(args):
    parser = argparse.ArgumentParser(prog="python -m tools.setup")
    actions = parser.add_subparsers(dest="action", required=True)
    scan = actions.add_parser("inventory")
    scan.add_argument("root", type=Path)
    scan.add_argument("--program", action="append", default=[])
    setup = actions.add_parser("restore")
    setup.add_argument("names", nargs="*")
    mode = setup.add_mutually_exclusive_group()
    mode.add_argument("--verify", metavar="DIGEST")
    mode.add_argument("--apply", metavar="DIGEST")
    options = parser.parse_args(args)
    if options.action == "inventory":
        print(json.dumps(inventory(options.root.resolve(), options.program)))
    else:
        restore(options.names, options.verify or options.apply, bool(options.apply))
