import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from tools import fixture
from tools._lib import MILESTONES, ROOT, fail, read, write, write_bytes

RUNNER = """import os, subprocess, sys, tempfile
from pathlib import Path
if len(sys.argv) == 1:
    subprocess.run([sys.executable, __file__, 'child'], check=True)
else:
    paths = [Path.cwd() / 'object', Path(os.environ['XDG_CACHE_HOME']) / 'cache',
             Path.home() / 'log', Path(tempfile.gettempdir()) / 'scratch']
    for path in paths:
        path.write_text('sample', encoding='utf-8')
        print(path)
"""
PROGRAM = """from pathlib import Path
print(Path(__file__).with_name('data').read_text(encoding='utf-8'))
"""


def selftest():
    temp = MILESTONES / "tmp"
    temp.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=temp) as sample:
        root = Path(sample)
        for name in (".gitignore", "tools/__init__.py", "tools/_lib.py", "tools/experiment.py", "tools/experiment_worker.py", "tools/pre_write.py", "tools/wiki_write.py", "tools/build_wiki_bundle.py"):
            write_bytes(root / name, (ROOT / name).read_bytes())
        subprocess.run(["git", "init", "-q"], cwd=root, check=True)

        def call(*args, expected="", module="experiment"):
            # the program of a run writes to the output that it inherits, so a run and a close keep their process
            result = fixture.process([sys.executable, "-B", "-m", "tools." + module, *args], cwd=root, input="" if args[0] in ("run", "close") else None)
            out = result.stdout + result.stderr
            if bool(result.returncode) != bool(expected) or expected not in out:
                fail(f"experiment selftest {args}: expected {expected or 'success'}, got {out}")
            return out.replace("\r", "").strip()

        def apply(*args, expected=""):
            preview = call("close", *args)
            if "--apply " not in preview or "keep  PROJECT.md" not in preview:
                fail(f"incomplete preview: {preview}")
            return call("close", *args, "--apply", preview.split()[-1], expected=expected)

        if "close EXP002" not in call("--help") or "experiment-sandbox-v1" not in call("--help"):
            fail("the usage text lacks the command examples")
        index = root / "experiments/EXPERIMENTS.md"
        overview = "# Experiments\n\nRun the prototype.\n"
        write(index, overview)
        call("check")
        for args in (("index",), ("create", "trial", "Trial", "What worked?")):
            call(*args, expected="authored")
            if read(index) != overview or list(index.parent.iterdir()) != [index]:
                fail("an index collision changed the project")
        index.unlink()
        shared = root / "shared/input.txt"
        write(shared, "original")
        for number in (1, 2, 3):
            title = f"Sample {number}"
            directory = root / call("create", "sample", title, "Which option works?")
            if directory.name != f"EXP00{number}-sample" or list(directory.iterdir()) != [directory / "PROJECT.md"]:
                fail("unexpected experiment structure")
            doc = directory / "PROJECT.md"
            body = read(doc).replace("Pending", "See the run.").replace("summary: \"Which option works?\"", 'summary: "Both samples tie."')
            write(doc, body + "\n[Input](../../shared/input.txt)\n[Compare](tools/run.py)\n")
            write(directory / "tools/run.py", RUNNER)
            if number <= 2:
                for mode in ("debug", "release"):
                    write(directory / "tmp" / mode / "start.py", PROGRAM)
                    write(directory / "tmp" / mode / "data", mode)
                output = call("run", f"EXP00{number}", "tools/run.py")
                if sorted(Path(line) for line in output.splitlines()) != sorted(directory / "tmp" / n for n in ("scratch", "object", "cache", "log")):
                    fail(f"unexpected child outputs: {output}")
        first, second, third = (index.parent / f"EXP00{n}-sample" for n in (1, 2, 3))
        call("check", expected="stale")
        call("index")
        saved = index.read_bytes()
        call("index")
        if saved != index.read_bytes() or call("list") != read(index).strip():
            fail("index changed on regeneration")
        write(index, read(index) + "Project notes.\n")
        call("pause", "EXP001", expected="authored")
        if "status: active" not in read(first / "PROJECT.md") or "Project notes." not in read(index):
            fail("index collision changed an active experiment")
        write_bytes(index, saved)
        call("experiments/EXPERIMENTS.md", module="pre_write", expected="Generated file")
        duplicate = index.parent / "EXP001-duplicate/PROJECT.md"
        write(duplicate, read(first / "PROJECT.md"))
        call("check", expected="duplicate")
        duplicate.unlink()
        duplicate.parent.rmdir()
        call("pause", "EXP001")
        call("run", "EXP001", "tools/run.py", expected="paused")
        shutil.rmtree(first / "tmp")
        call("resume", "EXP001")
        call("resume", "EXP001", expected="active")
        call("run", "EXP001", "tools/run.py")
        if read(first / "tmp/object") != "sample" or read(second / "tmp/release/data") != "release":
            fail("resume or isolation failed")
        bad = first / "tmp/bad.py"
        write(bad, "from pathlib import Path\nPath('../file').write_text('oops', encoding='utf-8')\n")
        call("run", "EXP001", "tmp/bad.py", expected="outside experiment paths")
        write(bad, "import shutil\nshutil.rmtree('../../../shared')\n")
        call("run", "EXP001", "tmp/bad.py", expected="outside experiment paths")
        write(bad, "import sys\nsys.audit('os.rename', 'object', 'input.txt', -1, 12345)\n")
        call("run", "EXP001", "tmp/bad.py", expected="unsupported experiment directory descriptor")
        write(bad, "import tempfile\nfrom pathlib import Path\n"
                   "with tempfile.TemporaryDirectory() as d:\n"
                   "    (Path(d) / 'data').write_text('scratch', encoding='utf-8')\n")
        call("run", "EXP001", "tmp/bad.py")
        if os.open in os.supports_dir_fd:
            for operation in ("os.remove('input.txt', dir_fd=fd)", "os.rename('object', 'input.txt', dst_dir_fd=fd)",
                              "os.open('input.txt', os.O_WRONLY | os.O_TRUNC, dir_fd=fd)"):
                write(bad, f"import os\nfd = os.open('../../../shared', os.O_RDONLY)\n{operation}\n")
                call("run", "EXP001", "tmp/bad.py", expected="outside experiment paths")
        if read(shared) != "original":
            fail("a local tool changed a shared input")
        write(bad, "import subprocess\nsubprocess.run(['unknown-tool'])\n")
        call("run", "EXP001", "tmp/bad.py", expected="unsupported experiment child")
        call("run", "EXP001", "tmp/object", expected="cannot isolate")
        call("run", "EXP001", "--sandbox", sys.executable, "tmp/object", expected="incompatible experiment sandbox")
        if (first / "file").exists():
            fail("a tool escaped its experiment")
        close = ("EXP001", "--outcome", "Negative", "--build", "release/start.py")
        write(first / "tmp/release/start.py", PROGRAM)
        call("close", *close, "--remove", "../../shared/input.txt", expected="disposable file")
        preview = call("close", *close)
        write(first / "tmp/new", "other")
        call("close", *close, "--apply", preview.split()[-1], expected="preview changed")
        if os.name == "nt":
            subprocess.run(["cmd", "/c", "mklink", "/J", first / "tmp/link", shared.parent], check=True, capture_output=True)
        else:
            (first / "tmp/link").symlink_to(shared.parent, target_is_directory=True)
        call("close", *close, expected="unsafe experiment path")
        link = first / "tmp/link"
        link.rmdir() if os.name == "nt" else link.unlink()
        (first / "build").mkdir()
        apply(*close, expected="command failed")
        if "status: active" not in read(first / "PROJECT.md") or "active" not in read(index):
            fail("failed build check closed the experiment")
        write(first / "build/release/data", "sample")
        if apply(*close) != "sample":
            fail("retained program could not read its companion")
        saved = (read(index), read(first / "PROJECT.md"))
        call("close", *close)
        if saved != (read(index), read(first / "PROJECT.md")):
            fail("repeated close changed the documents")
        (first / "build/debug").mkdir()
        call("check", expected="exactly one")
        (first / "build/debug").rmdir()
        call("resume", "EXP001", expected="closed")
        write(first / "tmp", "unrelated")
        write(second / "PROJECT.md", read(second / "PROJECT.md").replace("Both samples tie.", "One sample wins."))
        call("index")
        if "One sample wins." not in read(index) or read(first / "tmp") != "unrelated":
            fail("index used another experiment's temporary storage")
        (first / "tmp").unlink()
        debug = ("EXP002", "--outcome", "Positive", "--build", "debug/start.py")
        call("close", *debug, expected="debug build requires")
        if apply(*debug, "--debug-reason", "Keep diagnostics.") != "debug" or (second / "build/release").exists():
            fail("unexpected debug package")
        write(third / "results/selection.txt", "equal")
        write(third / "tools/disposable.py", "pass")
        write(third / "src/old/other.py", "pass")
        write(third / "tmp/raw.log", "raw")
        data = ("EXP003", "--outcome", "Inconclusive", "--remove", "tools/disposable.py", "--remove", "src/old")
        call("close", *data, expected="link and describe")
        write(third / "PROJECT.md", read(third / "PROJECT.md") + "[Evidence](results/selection.txt)\n")
        apply(*data)
        if ((third / "build").exists() or (third / "tools/disposable.py").exists() or (third / "src/old").exists() or read(shared) != "original"
                or any((folder / "tmp").exists() for folder in (first, second, third))
                or "Both samples tie." not in read(index) or not (third / "tools/run.py").exists()):
            fail("cleanup removed useful data or retained redundant files")
        write(root / "tools/project.toml", 'project_tools = "utilities"\ncode_folders = ["src"]\n')
        write(root / "src/use.py", 'import runpy\nrunpy.run_path("experiments/EXP003-sample/tools/run.py")\n')
        call("check", expected="promote experiment code")
        write(root / "utilities/compare.py", "def compare(left, right):\n    return left == right\n")
        write(root / "src/use.py", "from utilities.compare import compare\nprint(compare(1, 1))\n")
        call("check")
        subprocess.run([sys.executable, "-B", "-m", "src.use"], cwd=root, check=True, capture_output=True)
    print("experiment selftest passed")
