import atexit
import hashlib
import importlib.machinery
import importlib.util
import io
import os
import runpy
import shutil
import subprocess
import sys
import threading
import traceback
from pathlib import Path

from tools._lib import ROOT


def files(patterns):
    """The files of this checkout that match the patterns, by their names. Each selftest reads them in place."""
    return {path.relative_to(ROOT).as_posix(): path for pattern in patterns for path in ROOT.glob(pattern) if path.is_file()}


def copy(root, patterns):
    for name, path in files(patterns).items():
        target = Path(root) / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)


def link(root, name):
    """Puts a large file of this checkout into a fixture that only reads it, as a hard link where the volume has one.
    A file that the checkout does not hold stays out."""
    if not (ROOT / name).is_file():
        return
    target = Path(root) / name
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(ROOT / name, target)
    except OSError:
        shutil.copy2(ROOT / name, target)


CODE = {}
LOCK = threading.RLock()


def hook():
    spec = importlib.util.spec_from_file_location("tools_shared_source", HOOK / "sitecustomize.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


HOOK = ROOT / "tools/shared_source"
SHIM = hook()


class Loader(importlib.machinery.SourceFileLoader):
    def get_code(self, fullname):
        data = Path(self.path).read_bytes()
        key = hashlib.sha256(data).digest()
        if key not in CODE:
            CODE[key] = compile(data, self.path, "exec", dont_inherit=True)
        return CODE[key]


class Finder(SHIM.Finder):
    loader = Loader


def share():
    """Lets each later tool call of this process take the tools from this checkout, in this process and in each process
    that it starts. A fixture project then needs no copy of the tools."""
    os.environ[SHIM.SOURCE] = str(ROOT)
    os.environ["PYTHONPATH"] = os.pathsep.join([str(HOOK), *filter(None, [os.environ.get("PYTHONPATH")])])


def below(module, folder):
    places = [getattr(module, "__file__", None), *getattr(module, "__path__", ())]
    return any(place and Path(place).resolve().is_relative_to(folder) for place in places)


class Capture:
    """Sends one output stream of this process, and of each process that it starts, into a pipe and reads the pipe. The
    stream has the encoding of a pipe of the platform, as the output of a real process has."""

    def __init__(self, number, errors):
        self.number, self.data, self.saved = number, b"", os.dup(number)
        reader, writer = os.pipe()
        os.dup2(writer, number)
        os.close(writer)
        self.thread = threading.Thread(target=self.read, args=(reader,))
        self.thread.start()
        self.stream = open(number, "w", closefd=False, errors=errors, newline="")

    def read(self, reader):
        with open(reader, "rb") as pipe:
            self.data = pipe.read()

    def close(self):
        try:
            self.stream.flush()
        finally:
            os.dup2(self.saved, self.number)
            os.close(self.saved)
            self.thread.join()
        return self.data.decode("utf-8", errors="replace").replace("\r\n", "\n")


def call(name, *args, cwd=None, env=None, stdin=None):
    """Runs `python -m <name> <args>` in this process and returns its exit code and its output as a completed process.
    The modules of the work folder load anew for each call, so no state of a module survives it. The arguments, the
    streams, the environment, the work folder and the exit handlers return to their state before the call. `env` adds
    to the environment, and a value of None removes a variable. The call counts as a run in the foreground of a tool
    that waits for it."""
    folder = Path(cwd or ROOT).resolve()
    with LOCK:
        for stream in (sys.stdout, sys.stderr):
            stream.flush()
        out, err = Capture(1, "strict"), Capture(2, "backslashreplace")
        saved = (sys.argv, sys.path, sys.meta_path, sys.stdin, sys.stdout, sys.stderr, os.getcwd(), dict(os.environ), atexit.register, atexit.unregister)
        before = dict(sys.modules)
        handlers, tops = [], {"tools", name.split(".")[0]}
        try:
            for known in [known for known in sys.modules if known.split(".")[0] in tops]:
                del sys.modules[known]
            sys.argv = [name, *map(str, args)]
            sys.path = [str(folder), *(place for place in sys.path if Path(place or ".").resolve() not in (folder, ROOT.resolve()))]
            sys.meta_path = [Finder(folder, {**os.environ, **(env or {})}.get(SHIM.SOURCE)), *(finder for finder in sys.meta_path if not hasattr(finder, "shared"))]
            if stdin is not None:
                sys.stdin = io.TextIOWrapper(io.BytesIO(stdin.encode()), encoding="utf-8")
            sys.stdout, sys.stderr = out.stream, err.stream
            os.chdir(folder)
            os.environ["CI"] = "1"
            for key, value in (env or {}).items():
                os.environ.pop(key, None) if value is None else os.environ.__setitem__(key, value)
            atexit.register = lambda function, *rest, **options: handlers.append((function, rest, options)) or function
            atexit.unregister = lambda function: handlers.__setitem__(slice(None), [item for item in handlers if item[0] != function])
            importlib.invalidate_caches()
            code = 0
            try:
                runpy.run_module(name, run_name="__main__", alter_sys=True)
            except SystemExit as error:
                code = error.code if isinstance(error.code, int) else 0 if error.code is None else 1
                if code == 1 and not isinstance(error.code, int):
                    print(error.code, file=sys.stderr)
            except Exception:
                traceback.print_exc()
                code = 1
            for function, rest, options in reversed(handlers):
                function(*rest, **options)
        finally:
            text = [out.close(), err.close()]
            sys.argv, sys.path, sys.meta_path, sys.stdin, sys.stdout, sys.stderr = saved[:6]
            os.chdir(saved[6])
            for key in set(os.environ) - set(saved[7]):
                del os.environ[key]
            os.environ.update({key: value for key, value in saved[7].items() if os.environ.get(key) != value})
            atexit.register, atexit.unregister = saved[8:]
            for known in [known for known, module in sys.modules.items() if before.get(known) is not module and (known.split(".")[0] in tops or below(module, folder))]:
                del sys.modules[known]
            sys.modules.update({known: module for known, module in before.items() if known not in sys.modules})
    return subprocess.CompletedProcess([name, *args], code, *text)


def process(args, cwd=None, env=None, input=None):
    """Runs a command with its output captured as text. `env` adds to the environment, and a value of None removes a
    variable. A call of `python -m <module>` without input runs in this process."""
    args = [str(arg) for arg in args]
    rest = args[2:] if args[1:2] == ["-B"] else args[1:]
    if args[0] == sys.executable and input is None and rest[:1] == ["-m"] and len(rest) > 1:
        return call(rest[1], *rest[2:], cwd=cwd, env=env)
    env = {key: value for key, value in {**os.environ, **env}.items() if value is not None} if env else None
    return subprocess.run(args, cwd=cwd, env=env, input=input, capture_output=True, encoding="utf-8", errors="replace")


def shell(args, cwd=None, env=None):
    """The exit code and the whole output of `process`."""
    result = process(args, cwd=cwd, env=env)
    return result.returncode, result.stdout + result.stderr
