import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import quote

from tools import agent_guard, fixture
from tools._lib import MILESTONES, ROOT, read, write


CHECKER = '''import json, sys
from pathlib import Path
from xml.etree import ElementTree as xml

if sys.argv[1:] == ["--list"]:
    print(Path("rules.txt").read_text(encoding="utf-8"))
    sys.exit()
names = sys.argv[1:]
Path("selected").write_text(json.dumps(names), encoding="utf-8")
mode = Path("mode").read_text(encoding="utf-8")
if mode == "slow":
    import time
    time.sleep(2)
    mode = "clean"
if mode == "graphics":
    from tools.test import load_project, slot_holders
    if not slot_holders(load_project()):
        sys.exit("no graphics slot")
if mode in ("silent", "exit") or mode == "partial" and names == ["chapter_heading"]:
    sys.exit(7 if mode == "exit" else 0)
report = xml.Element("testsuites")
suite = xml.SubElement(report, "testsuite")
for name in names:
    if mode == "missing":
        continue
    case = xml.SubElement(suite, "testcase", name=name)
    if mode == "qualified":
        group, _, title = name.partition(" ")
        case.set("classname", group)
        case.set("name", title)
    if mode == "mismatch":
        case.set("classname", "other")
    if mode in ("skipped", "failure", "error"):
        xml.SubElement(case, mode)
    if mode == "mixed":
        xml.SubElement(case, "failure")
    if mode == "incomplete":
        case.set("status", "running")
if mode == "worker":
    for i in range(31):
        xml.SubElement(xml.SubElement(suite, "testcase", name=str(i)), "skipped")
    xml.SubElement(xml.SubElement(suite, "testcase", name="worker"), "error", message="worker stopped")
if mode in ("setup", "mixed"):
    xml.SubElement(suite, "error", message="missing data")
if mode == "aggregate":
    report.set("errors", "1")
if mode == "extra":
    xml.SubElement(suite, "testcase", name="chapter_heading_large")
xml.ElementTree(report).write("report.xml")
sys.exit(1 if mode in ("worker", "failure", "error", "exit-with-report") else 0)
'''


GATE = '''import sys
from tools import test
code, text = test.execute("TEST", sys.argv[1:], changed=test.changed_tests("HEAD"))
print(text)
sys.exit(code)
'''


DEMAND_GATE = '''from pathlib import Path
from tools import test
from tools._lib import Problems, git

project = test.load_project()
title = project["on_demand"][0]
sample = Problems({"dir": Path("plan"), "archived": True})
head = git("rev-parse", "--short=12", "HEAD")
sample.records.append(sample.parse(f"- on demand passed S01 {title} {head} 2026-12-02", 1))
assert test.earlier_pass([sample], title, test.ON_DEMAND_RECORDS)[0]
assert not test.earlier_pass([sample], title.split()[-1], test.ON_DEMAND_RECORDS)[0]
other = Problems({"dir": Path("other"), "archived": True})
for line in (f"- manual passed S01 perf_scene {head} 2026-12-02", f"- on demand passed S02 perf_scene {head} 2026-12-02"):
    other.records.append(other.parse(line, 1))
assert test.earlier_pass([other], "perf_scene", test.ON_DEMAND_RECORDS)[0]["ids"] == ["S02", "perf_scene", head]
other.record(test.ON_DEMAND_RECORDS[1], "F02", "perf_scene", head)
assert not test.earlier_pass([other], "perf_scene", test.ON_DEMAND_RECORDS)[0]
assert test.earlier_pass([other], "perf_scene", test.MANUAL_RECORDS)[0]
assert test.demand_target("TEST", "test_perf") == "tests.test_file test_perf"
''' + GATE


def runner_cases():
    errors, count = [], 0
    folder = MILESTONES / "tmp"
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        root = Path(temp)
        tree = root / ".worktrees/M001-P001"
        fixture.share()
        write(root / "tools/_lib.py", read(ROOT / "tools/_lib.py"))
        write(root / ".agents/source/agents/reviewer.md", read(ROOT / ".agents/source/agents/reviewer.md"))
        write(root / "check.py", CHECKER)
        write(root / "tests/test_file.py", "def test_save(): pass\nchapter_heading = True\n")
        runner = f'"{Path(sys.executable).as_posix()}" check.py'
        bindings = f"""test_suite = '{runner} suite'
test_command = '{runner} {{names}}'
test_run_limit = 10
test_report = "report.xml"
review_commands = ["lint", "list"]
[commands]
lint = "git --version"
list = '{runner} --list'
[[language]]
tests = ["tests"]
extensions = [".py", ".ts"]
"""
        write(root / "tools/project.toml", bindings)
        for args in (["init", "-q"], ["add", "."], ["commit", "-qm", "test"], ["worktree", "add", "-q", "--detach", str(tree)]):
            subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=t@t", "-c", "core.hooksPath=.no-hooks",
                            "-c", "commit.gpgsign=false", *args], cwd=root, check=True)
        title = 'Chapter  1, title: [a+b] (x) "quoted" & $5'
        rule = "chapter_heading"
        label = "saves a route & exits"
        full = f"tests/routes.test.ts {label}"
        catalogue = f"test_list = '{runner} --list'\n"
        for folder in (root, tree):
            write(folder / "rules.txt", f"{full}\na shared title\nb shared title\na tools\n{rule}\n{rule}_large\n{title}\nrepeat\nrepeat\ntests\nunit file::test_save\n")
            write(folder / "tools/project.toml", catalogue + bindings)

        def check(mode, *args, cwd=tree, code=0, selected=None, output="", module="tools.test"):
            nonlocal count
            count += 1
            marker = cwd / "selected"
            marker.unlink(missing_ok=True)
            write(cwd / "mode", mode)
            result = fixture.call(module, *args, cwd=root if "--worktree" in args else cwd)
            text = result.stdout + result.stderr
            ran = json.loads(read(marker)) if marker.exists() else None
            if (result.returncode != code if code is not None else not result.returncode) or output not in text or ran != selected:
                errors.append(f"{mode} {args}: selected {ran}, exit {result.returncode}: {text}")

        count += 1
        result = fixture.process([sys.executable, "-B", "-m", "tools.test", "lint"], cwd=tree, env={"CI": None}, input="")
        if result.returncode or "exit: 0" not in result.stdout:
            errors.append(f"a command run in its own process below this tool must pass: {result.stdout}{result.stderr}")
        chosen = ("--worktree", str(tree))
        check("clean", *chosen, rule, selected=[rule], output="passed 1")
        check("clean", *chosen, "unknown", code=1)
        check("qualified", "--review", *chosen, f"TEST {label} passes", selected=[full], output="passed 1")
        check("clean", "--review", rule, cwd=root, selected=[rule], output="passed 1")
        check("clean", "--review", "test_save", cwd=root, selected=["unit file::test_save"], output="passed 1")
        check("clean", "--review", f"TEST {title} passes", cwd=root, selected=[title], output="passed 1")
        for selector in ((label,), (full,), ("--encoded", quote(full, safe=""))):
            check("qualified", "--review", *selector, cwd=root, selected=[full], output="passed 1")
        check("mismatch", "--review", label, cwd=root, selected=[full], code=1, output="unexpected checks")
        check("clean", "--review", "shared title", cwd=root, code=1, output="ambiguous")
        for name in ("repeat", "tests", "tools", "chapter*", "chapter", "unknown"):
            check("clean", "--review", name, cwd=root, code=1)
        write(root / "tools/project.toml", bindings)
        check("clean", "--review", *chosen, code=1)
        check("clean", "--review", *chosen, "lint")
        check("clean", "--review", *chosen, "list")
        encoded = quote(title, safe="")
        command = f"python -m tools.test --review --encoded {encoded}"
        if agent_guard.bash_refusal("reviewer", command) or not agent_guard.bash_refusal("reviewer", command + " && git status"):
            errors.append("the reviewer must be able to pass the encoded title alone")
        check("clean", "--review", *chosen, "--encoded", encoded, selected=[title])
        check("clean", "--review", *chosen, "--encoded", "lint", code=1)
        check("clean", "--review", "test_save", cwd=root, selected=["test_save"])
        check("clean", "--review", "tests test_save", cwd=root, code=1)
        check("worker", "--review", "test_save", cwd=root, selected=["test_save"], code=1, output="skipped 31")
        check("error", "--fails", "test_save", cwd=root, selected=["test_save"], code=1)
        write(root / "tests/sample-case.test.ts", 'test("saves a route", () => {});\n')
        write(root / "gate.py", GATE)
        check("clean", "saves a route", cwd=root, module="gate", selected=["saves a route", "sample-case.test"], output="passed 2")
        check("clean", "sample-case", cwd=root, module="gate", code=1, output="this run built nothing")
        check("clean", "--review", "sample-case.test", cwd=root, code=1)
        write(root / "tests/--group.test.ts", 'test("groups routes", () => {});\n')
        check("clean", "groups routes", cwd=root, module="gate", code=1, output="--group.test")
        write(root / "tools/project.toml", catalogue + bindings.replace('["lint", "list"]', '["lint"]'))
        write(root / "rules.txt", f"{rule}\n")
        check("clean", "--review", rule, cwd=root, code=1)
        check("clean", "MANUAL sample", cwd=root, code=1, output="MANUAL")
        for mode in ("worker", "setup", "aggregate", "exit-with-report"):
            check(mode, rule, code=1, selected=[rule], output="passed 1")
        for mode in ("missing", "skipped", "incomplete", "extra"):
            check(mode, rule, code=1, selected=[rule])
        write(tree / "report.xml", f'<testsuite><testcase name="{rule}"/></testsuite>')
        check("silent", rule, code=1, selected=[rule])
        for mode in ("worker", "setup", "aggregate", "error", "mixed"):
            check(mode, "--fails", rule, code=1, selected=[rule], output="no failing run")
        check("failure", "--fails", rule, selected=[rule], output="failed as it must")
        write(tree / "tools/project.toml", catalogue + bindings.replace("{names}", "{name}"))
        check("partial", rule, title, code=1, selected=[title], output="missing report")
        check("failure", title, code=1, selected=[title], output="fails each time")
        write(tree / "tools/project.toml", catalogue + bindings.replace('test_report = "report.xml"', ""))
        check("exit", rule, code=7, selected=[rule])
        check("silent", rule, selected=[rule])
        if os.name == "nt":
            write(tree / "bin/check.py", CHECKER)
            write(tree / "tools/project.toml", catalogue + bindings.replace("check.py", r"bin\check.py"))
            check("clean", rule, selected=[rule])
        write(tree / "tests/test_file.py", "def test_save(): pass\ndef test_load(): pass\ndef test_perf(): pass\n")
        write(tree / "rules.txt", "tests.test_file test_save\ntests.test_file test_load\ntests.test_file test_perf\ntests.test_file_extra test_one\n")
        limits = f"on_demand = ['{title}', 'tests.test_file test_perf']\ngraphics_tests = ['tests.test_file test_save']\n"
        write(tree / "tools/project.toml", limits + catalogue + bindings)
        write(tree / "gate.py", DEMAND_GATE)
        check("clean", "test_perf", "test_save", code=1, output="runs alone")
        check("graphics", "--review", *chosen, "test_save", selected=["tests.test_file test_save"])
        check("clean", "test_save", module="gate", selected=["tests.test_file test_save", "tests.test_file test_load"], output="skipped the on-demand check")
        write(tree / "tools/project.toml", "on_demand_run_limit = 30\n" + limits.replace("graphics_tests", "unused") + catalogue + bindings.replace("test_run_limit = 10", "test_run_limit = 1"))
        check("slow", "test_perf", selected=["tests.test_file test_perf"], output="passed 1")
        check("slow", "test_load", code=None, selected=["tests.test_file test_load"], output="hang: the run reached the time limit of 1 seconds")
    return errors, count


if __name__ == "__main__":
    failures, total = runner_cases()
    if failures:
        sys.exit("\n".join(failures))
    print(f"runner selftest passed: {total} checks")
