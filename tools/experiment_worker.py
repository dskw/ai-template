import os
import runpy
import stat
import subprocess
import sys
import tempfile
from pathlib import Path


def run():
    tmp, root, inputs = map(Path, sys.argv[1:4])
    prefix = [sys.executable, "-I", "-B", "-S", __file__, *sys.argv[1:4]]
    del sys.argv[1:4]
    script = Path(sys.argv[1]).resolve(strict=True)
    changes = {"os.mkdir", "os.remove", "os.rmdir", "os.rename", "os.chmod", "os.truncate", "os.utime", "os.chown", "shutil.rmtree"}
    forbidden = {"os.system", "os.link", "os.symlink", "os.exec", "os.spawn", "os.posix_spawn", "os.startfile",
                 "os.fork", "os.forkpty", "ctypes.dlopen", "os.setxattr", "os.removexattr"}
    directories = {}
    open_file = os.open

    def relative(value, descriptor):
        path = Path(os.fsdecode(value))
        if descriptor not in (None, -1) and not path.is_absolute():
            folder = directories.get(descriptor)
            if folder is None or not os.path.samefile(folder, descriptor):
                raise PermissionError("unsupported experiment directory descriptor")
            path = folder / path
        return path

    def open_at(path, flags, mode=0o777, *, dir_fd=None):
        if dir_fd is not None:
            path = relative(path, dir_fd)
        fd = open_file(path, flags, mode)
        if stat.S_ISDIR(os.fstat(fd).st_mode):
            directories[fd] = Path(os.fsdecode(path)).resolve()
        return fd

    def audit(event, args):
        if event == "subprocess.Popen":
            program, command, _, env = args
            valid = (command.startswith(subprocess.list2cmdline(prefix) + " ") if isinstance(command, str)
                     else command[:len(prefix)] == prefix)
            if program != sys.executable or env is not None or not valid:
                raise PermissionError("unsupported experiment child")
        elif event in forbidden:
            raise PermissionError(f"unsupported experiment operation {event}")
        elif event in changes or event == "open":
            descriptors = args[-2:] if event == "os.rename" else args[-1:]
            if event in ("open", "os.truncate"):
                descriptors = (None,)
            for value, descriptor in zip(args, descriptors):
                if isinstance(value, int):
                    if event == "open":
                        continue
                    raise PermissionError("unsupported experiment file descriptor")
                path = relative(value, descriptor).resolve()
                if path.is_relative_to(tmp):
                    continue
                if event == "open" and not args[2] & (os.O_WRONLY | os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_TRUNC):
                    if path.is_relative_to(inputs) or path.is_relative_to(sys.base_prefix):
                        continue
                raise PermissionError(f"outside experiment paths: {path}")

    class Child(subprocess.Popen):
        def __init__(self, args, **kwargs):
            if (not isinstance(args, (list, tuple)) or len(args) < 2 or args[0] != sys.executable
                    or kwargs.get("shell") or kwargs.get("executable") or kwargs.get("env") is not None):
                raise PermissionError("unsupported experiment child")
            kwargs["executable"] = sys.executable
            super().__init__([*prefix, *args[1:]], **kwargs)

    if script.suffix != ".py" or not script.is_relative_to(root):
        raise PermissionError(f"unsupported experiment script: {script}")
    sys.addaudithook(audit)
    if os.open in os.supports_dir_fd:
        os.open = open_at
    subprocess.Popen = Child
    tempfile.tempdir = str(tmp)
    sys.path.insert(0, str(script.parent))
    sys.argv.pop(0)
    runpy.run_path(str(script), run_name="__main__")


if __name__ == "__main__":
    run()
