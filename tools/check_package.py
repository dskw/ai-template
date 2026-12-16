import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from tools._lib import LOG_FOLDER, MILESTONES, ROOT, Fail, command_table, fail, load_project, main, parse_check, plan_dirs, run as shell, stop_package, take_option

PACKAGE_FOLDER = "manual-check"
README = "readme.txt"
README_LINES = 20
PLATFORMS = {"win32": "windows", "linux": "linux", "darwin": "macos"}
USAGE = 'usage: python -m tools.check_package <plan id|milestone> --readme "<text>" [--mode <name>] ... | selftest'


def binding_errors(project):
    """The errors of the section `[check_package]` of the bindings. The section is optional."""
    if "check_package" not in project:
        return []
    section = project["check_package"]
    name = "tools/project.toml: [check_package]"
    if not isinstance(section, dict):
        return [f"{name} must be a table"]
    found = []
    build = section.get("build")
    commands = project.get("commands", {})
    if not isinstance(build, str) or not isinstance(commands, dict) or not isinstance(commands.get(build), str) or not commands[build].strip():
        found.append(f"{name}: build must name an entry of [commands]")
    port = section.get("agent_port")
    if not isinstance(port, int) or isinstance(port, bool) or not 1024 <= port <= 64535:
        found.append(f"{name}: agent_port must be the first port of the packages, a number from 1024 to 64535")
    settle = section.get("settle_seconds")
    if not isinstance(settle, int) or isinstance(settle, bool) or settle < 1:
        found.append(f"{name}: settle_seconds must be a number of seconds")
    for key in ("files", "settings", "programs", "modes", "test_arguments"):
        table = section.get(key, {})
        if not isinstance(table, dict) or not all(isinstance(value, str) for value in table.values()):
            found.append(f"{name}: {key} must map names to text")
    programs = section.get("programs", {})
    if not isinstance(programs, dict) or not programs or not all(isinstance(value, str) and value.strip() for value in programs.values()):
        found.append(f"{name}: programs must name at least one program of the package")
    if found:
        return found
    for mode, line in section.get("modes", {}).items():
        if not line.split() or line.split()[0] not in programs:
            found.append(f"{name}: the mode {mode} must start with a program of programs")
    for program in section.get("test_arguments", {}):
        if program not in programs:
            found.append(f"{name}: test_arguments names the program {program}, which programs does not hold")
    return found


def binding():
    project = load_project()
    found = binding_errors(project)
    if "check_package" not in project:
        found.append("tools/project.toml: [check_package] is missing. Supply build, agent_port, settle_seconds and programs")
    platform = PLATFORMS.get(sys.platform, sys.platform)
    scripts = project.get("start_script", {})
    script_type = scripts.get(platform) if isinstance(scripts, dict) else None
    if not isinstance(script_type, str) or not script_type.strip() or "." in script_type:
        found.append(f"tools/project.toml: [start_script] needs a file type without a dot for {platform}")
    if found:
        fail("\n".join([*found, "Run project-update with no active plan to bind the manual package (D2916, D2929)"]))
    return project["check_package"], script_type


def manual_errors(checks):
    for text in checks:
        check = parse_check(text)
        if check and check[0] == "MANUAL":
            try:
                binding()
            except Fail as error:
                return [f"{text}: {error}"]
            break
    return []


def warn_manual(checks):
    for error in manual_errors(checks):
        print(f"warning: {error}")


def target(name, section):
    """The package folder, the log folder and the agent port of a plan or of the milestone close."""
    if name == "milestone":
        return MILESTONES / "tmp" / PACKAGE_FOLDER, MILESTONES / "tmp" / LOG_FOLDER, section["agent_port"]
    match = re.fullmatch(r"M\d{3}-P(\d{3})", name)
    folders = [folder for folder in plan_dirs() if folder.parent.name != "archive" and folder.name.startswith(name + "-")]
    if not match or not folders:
        fail(f"{name} is no active plan of this work tree and not 'milestone'\n{USAGE}")
    tmp = folders[0] / "tmp"
    return tmp / PACKAGE_FOLDER, tmp / LOG_FOLDER, section["agent_port"] + int(match.group(1))


def script_text(script_type, program, arguments):
    """A start script that calls its program by its full path and passes its own arguments on."""
    words = " ".join(arguments)
    if script_type == "bat":
        return f'@echo off\r\n"%~dp0{program}"{" " + words if words else ""} %*\r\n'
    return f'#!/bin/sh\nexec "$(cd "$(dirname "$0")" && pwd)/{program}"{" " + words if words else ""} "$@"\n'


def scripts(section, modes, script_type):
    """The start scripts of the package: one per program and one per named mode. Each entry holds the file name, the
    text and the arguments of the test start."""
    found = []
    tests = section.get("test_arguments", {})
    for name, program in section["programs"].items():
        found.append((f"start_{name}.{script_type}", script_text(script_type, program, []), tests.get(name, "").split()))
    for mode in modes:
        if mode not in section.get("modes", {}):
            fail(f"tools/project.toml: [check_package] modes has no mode {mode}")
        program, *arguments = section["modes"][mode].split()
        found.append((f"start_{mode}.{script_type}", script_text(script_type, section["programs"][program], arguments), tests.get(program, "").split()))
    return found


def readme_text(text, names):
    lines = [line.rstrip() for line in text.strip().replace("\r\n", "\n").split("\n")]
    lines += ["", "Start scripts: " + ", ".join(names)]
    if len(lines) > README_LINES:
        fail(f"the readme has {len(lines)} lines with the list of the scripts, max {README_LINES}")
    if not text.strip() or not all(line.isascii() for line in lines):
        fail("the readme needs a text in ASCII: what to start, what to check and what to answer")
    return "\r\n".join(lines) + "\r\n" if os.name == "nt" else "\n".join(lines) + "\n"


def write_text(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    with open(temp, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)
    os.replace(temp, path)


def package_processes(folder):
    """The processes whose program lies in the package folder."""
    import psutil

    found = []
    root = os.path.normcase(str(folder.resolve()))
    for process in psutil.process_iter(["exe"]):
        exe = process.info.get("exe")
        if exe and os.path.normcase(exe).startswith(root + os.sep):
            found.append(process)
    return found


def stop(processes):
    import psutil

    for process in processes:
        try:
            process.kill()
        except psutil.NoSuchProcess:
            pass
    psutil.wait_procs(processes, timeout=10)
    return [process.pid for process in processes if process.is_running() and process.status() != psutil.STATUS_ZOMBIE]


def try_script(path, arguments, settle, folder, log):
    """Starts a script once with the arguments of the test start, outside its own folder. The start passes when it
    still runs after `settle` seconds. Stops exactly the processes that this start began: the tree of the script and
    each later process of a program of the package. Returns an error or None."""
    import psutil

    before = {process.pid for process in package_processes(folder)}
    command = ["cmd", "/c", str(path), *arguments] if path.suffix == ".bat" else ["sh", str(path), *arguments]
    log.parent.mkdir(parents=True, exist_ok=True)
    with open(log, "wb") as output:
        process = subprocess.Popen(command, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT)
        deadline = time.monotonic() + settle
        while time.monotonic() < deadline and process.poll() is None:
            time.sleep(0.2)
        try:
            started = [psutil.Process(process.pid), *psutil.Process(process.pid).children(recursive=True)]
        except psutil.NoSuchProcess:
            started = []
        started += [item for item in package_processes(folder) if item.pid not in before and item.pid not in {own.pid for own in started}]
        ended = process.poll()
        left = stop(started)
        process.wait(timeout=10)
    if left:
        return f"{path.name}: the processes {' '.join(str(pid) for pid in left)} still run after the stop"
    if ended is not None:
        tail = log.read_bytes().decode("utf-8", errors="replace").strip()[-1500:]
        return f"{path.name}: ended within {settle} s with exit code {ended}, log {log}:\n{tail}"
    return None


def build(section, folder, files):
    command = command_table()[section["build"]]
    print(f"build: {command}", flush=True)
    code, output = shell(command)
    if code != 0:
        fail(f"the build failed:\n{output.rstrip()[-4000:]}")
    for name, source in files.items():
        path = ROOT / source
        if not path.exists():
            fail(f"tools/project.toml: [check_package] files: {source} does not exist after the build")
        if path.is_dir():
            shutil.copytree(path, folder / name)
        else:
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, folder / name)


def package(name, modes, readme):
    section, script_type = binding()
    folder, logs, port = target(name, section)
    entries = scripts(section, modes, script_type)
    text = readme_text(readme, [entry[0] for entry in entries])
    left = stop(package_processes(folder)) if folder.exists() else []
    if left:
        fail(f"the programs {' '.join(str(pid) for pid in left)} of the old package still run")
    shutil.rmtree(folder, ignore_errors=True)
    if folder.exists():
        fail(f"{folder} is in use and cannot be removed")
    folder.mkdir(parents=True)
    build(section, folder, section.get("files", {}))
    newline = "\r\n" if os.name == "nt" else "\n"
    for file_name, template in section.get("settings", {}).items():
        write_text(folder / file_name, template.replace("{agent_port}", str(port)).replace("\n", newline))
    for file_name, script, _ in entries:
        write_text(folder / file_name, script)
        if script_type != "bat":
            os.chmod(folder / file_name, 0o755)
    write_text(folder / README, text)
    errors = []
    for file_name, _, arguments in entries:
        error = try_script(folder / file_name, arguments, section["settle_seconds"], folder, logs / f"check-package-{Path(file_name).stem}.log")
        print(f"{file_name}: {'fail' if error else 'starts'}", flush=True)
        if error:
            errors.append(error)
    if errors:
        fail("\n".join(errors))
    print(f"agent port: {port}")
    print(f"package: {folder.resolve()}")


SAMPLE = {
    "build": "build",
    "agent_port": 47800,
    "settle_seconds": 1,
    "files": {"app.exe": "target/app.exe"},
    "settings": {"settings.yml": "client:\n  agent_port: {agent_port}\n"},
    "programs": {"server": "server.exe", "client": "app.exe"},
    "modes": {"gym": "client --gym"},
    "test_arguments": {"client": "--agent"},
}


def binding_cases():
    project = {"commands": {"build": "make"}, "check_package": SAMPLE}
    cases = [
        ("the sample binding", project, []),
        ("a build without a command", {**project, "commands": {}}, ["build must name"]),
        ("a mode of a missing program", {**project, "check_package": {**SAMPLE, "modes": {"gym": "viewer --gym"}}}, ["the mode gym"]),
        ("test arguments of a missing program", {**project, "check_package": {**SAMPLE, "test_arguments": {"viewer": "--agent"}}}, ["test_arguments names"]),
        ("no section", {"commands": {}}, []),
    ]
    errors = []
    for title, value, wanted in cases:
        found = binding_errors(value)
        if len(found) != len(wanted) or not all(any(part in line for line in found) for part in wanted):
            errors.append(f"binding, {title}: {found or 'no error'}")
    return errors, len(cases)


def script_cases():
    errors = []
    entries = scripts(SAMPLE, ["gym"], "bat")
    names = [entry[0] for entry in entries]
    if names != ["start_server.bat", "start_client.bat", "start_gym.bat"]:
        errors.append(f"the scripts of a package with a gym part: {names}")
    gym = dict((entry[0], entry) for entry in entries)["start_gym.bat"]
    if gym[1] != '@echo off\r\n"%~dp0app.exe" --gym %*\r\n' or gym[2] != ["--agent"]:
        errors.append(f"the gym script: {gym[1]!r} {gym[2]}")
    if any("cd " in entry[1] for entry in entries):
        errors.append("a bat script changes its folder")
    shell_script = scripts(SAMPLE, [], "sh")[1][1]
    if not shell_script.endswith('/app.exe" "$@"\n'):
        errors.append(f"the sh script: {shell_script!r}")
    try:
        scripts(SAMPLE, ["editor"], "bat")
        errors.append("an unknown mode passed")
    except Fail:
        pass
    text = readme_text("Start the gym.\nCheck the walk.\nAnswer yes or no.", names)
    if "Start scripts: start_server.bat, start_client.bat, start_gym.bat" not in text or text.count("\n") != 5:
        errors.append(f"the readme: {text!r}")
    for bad in ("", "\n".join(["line"] * 20), "Check the \u00e9"):
        try:
            readme_text(bad, names)
            errors.append(f"the readme {bad[:20]!r} passed")
        except Fail:
            pass
    return errors, 9


def target_cases():
    errors = []
    folder, logs, port = target("milestone", SAMPLE)
    if port != 47800 or folder != MILESTONES / "tmp" / PACKAGE_FOLDER or logs != MILESTONES / "tmp" / LOG_FOLDER:
        errors.append(f"the milestone target: {folder} {logs} {port}")
    for name in ("M999-P021", "plan", "M012"):
        try:
            target(name, SAMPLE)
            errors.append(f"the target {name} passed")
        except Fail:
            pass
    active = [folder for folder in plan_dirs() if folder.parent.name != "archive"]
    if active:
        plan_id = active[0].name[:9]
        folder, _, port = target(plan_id, SAMPLE)
        if port != 47800 + int(plan_id[-3:]) or folder != active[0] / "tmp" / PACKAGE_FOLDER:
            errors.append(f"the target {plan_id}: {folder} {port}")
    return errors, 4 + bool(active)


def start_cases():
    """A script that runs passes its test start and leaves no process of it; a script that ends at once fails."""
    import psutil

    errors = []
    folder = MILESTONES / "tmp" / "check-package-selftest"
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    try:
        suffix = "bat" if os.name == "nt" else "sh"
        python = f'"{sys.executable}"'
        runs, ends = folder / f"start_runs.{suffix}", folder / f"start_ends.{suffix}"
        marker = (folder / "pid").as_posix()
        runs.write_bytes(f"{python} -c \"import os,time; open('{marker}', 'w').write(str(os.getpid())); time.sleep(60)\"\n".encode())
        ends.write_bytes(f"{python} -c \"import sys; sys.exit(3)\"\n".encode())
        error = try_script(runs, [], 3, folder, folder / "runs.log")
        if error:
            errors.append(f"a script that runs: {error}")
        pid = int((folder / "pid").read_text(encoding="utf-8")) if (folder / "pid").is_file() else None
        if pid is None or psutil.pid_exists(pid) and psutil.Process(pid).status() != psutil.STATUS_ZOMBIE:
            errors.append(f"the program of the test start {pid} did not start or still runs")
        error = try_script(ends, [], 3, folder, folder / "ends.log")
        if not error or "exit code" not in error:
            errors.append(f"a script that ends at once: {error or 'passes'}")
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    return errors, 3


def stop_cases():
    """The stop of one package ends its own program and leaves the same program of another package running."""
    errors = []
    root = MILESTONES / "tmp" / "check-package-selftest-stop"
    shutil.rmtree(root, ignore_errors=True)
    started = []
    try:
        for name in ("one", "two"):
            (root / name).mkdir(parents=True)
            program = root / name / Path(sys.executable).name
            shutil.copy2(sys.executable, program)
            started.append(subprocess.Popen([str(program), "-c", "import time; time.sleep(60)"], stdin=subprocess.DEVNULL))
        time.sleep(1)
        stop_package(root / "one")
        time.sleep(1)
        if started[0].poll() is None:
            errors.append("the stop of the package one left its program running")
        if started[1].poll() is not None:
            errors.append("the stop of the package one ended the program of the package two")
    finally:
        for process in started:
            process.kill()
            process.wait(timeout=10)
        shutil.rmtree(root, ignore_errors=True)
    return errors, 2


def selftest():
    errors, count = [], 0
    for cases in (binding_cases, script_cases, target_cases, start_cases, stop_cases):
        found, number = cases()
        errors += found
        count += number
    if errors:
        fail("check_package selftest failed:\n" + "\n".join(errors))
    print(f"check_package selftest passed: {count} checks")


def run(args):
    if args == ["selftest"]:
        return selftest()
    readme = take_option(args, "--readme")
    modes = []
    while "--mode" in args:
        modes.append(take_option(args, "--mode"))
    if len(args) != 1 or readme is None:
        fail(USAGE)
    package(args[0], modes, readme)


if __name__ == "__main__":
    main(run)
