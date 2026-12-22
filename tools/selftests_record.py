import atexit
import os
import subprocess
import sys

RECORD = "SETUP_SELFTEST_RECORD"
HERE = os.path.dirname(os.path.abspath(__file__))
FOUND = set()
OPTIMIZED = 1


def started(code, offset):
    name = code.co_filename.replace("\\", "/")
    if code.co_flags & OPTIMIZED and "/tools/" in name and name.endswith(".py"):
        FOUND.add(name.rsplit("/tools/", 1)[1])
    return sys.monitoring.DISABLE


def save():
    try:
        with open(os.environ[RECORD], "a", encoding="utf-8") as handle:
            handle.write("".join(name + "\n" for name in sorted(FOUND)))
    except OSError:
        pass


def inherit(function):
    def start(self, args, *rest, **options):
        env = options.get("env")
        if env is not None and "PYTHONPATH" in env and HERE not in env["PYTHONPATH"].split(os.pathsep):
            options["env"] = {**env, "PYTHONPATH": HERE + os.pathsep + env["PYTHONPATH"]}
        function(self, args, *rest, **options)

    return start


def flush():
    """Ends the record of one selftest in a process that runs several."""
    save()
    FOUND.clear()
    sys.monitoring.restart_events()


def chain():
    folders = [os.path.abspath(folder or ".") for folder in sys.path]
    for folder in folders[folders.index(HERE) + 1 if HERE in folders else 0:]:
        other = os.path.join(folder, "sitecustomize.py")
        if os.path.isfile(other) and folder != HERE:
            with open(other, encoding="utf-8") as handle:
                exec(compile(handle.read(), other, "exec"), {"__name__": "sitecustomize", "__file__": other})
            return


if os.environ.get(RECORD) and __name__ == "sitecustomize":
    TOOL = 4
    sys.monitoring.use_tool_id(TOOL, "selftests")
    sys.monitoring.register_callback(TOOL, sys.monitoring.events.PY_START, started)
    sys.monitoring.set_events(TOOL, sys.monitoring.events.PY_START)
    subprocess.Popen.__init__ = inherit(subprocess.Popen.__init__)
    atexit.register(save)
    chain()
