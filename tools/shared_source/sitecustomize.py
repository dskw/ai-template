import importlib.abc
import importlib.machinery
import importlib.util
import os
import sys
from pathlib import Path

SOURCE = "SETUP_FIXTURE_SOURCE"
HERE = os.path.dirname(os.path.abspath(__file__))


class Finder(importlib.abc.MetaPathFinder):
    """Finds each module of a work folder, by default the current one at the import of a package. A module of `tools`
    that the folder lacks comes from the shared source and gets its place in the folder, so a fixture project needs no
    copy of the tools."""

    loader = importlib.machinery.SourceFileLoader
    shared = None

    def __init__(self, folder=None, source=None):
        self.folder, self.source = Path(folder) if folder else None, Path(source) if source else None

    def find_spec(self, fullname, path=None, target=None):
        parts = fullname.split(".")
        folder = Path(path[0]).parents[len(parts) - 2] if len(parts) > 1 and path else self.folder or Path.cwd()
        for root in (folder, self.source) if self.source and parts[0] == "tools" else (folder,):
            base = root.joinpath(*parts)
            package = base / "__init__.py"
            file = package if package.is_file() else base.with_name(base.name + ".py")
            if file.is_file():
                shown = folder.joinpath(*parts)
                origin = shown / "__init__.py" if file == package else shown.with_name(shown.name + ".py")
                return importlib.util.spec_from_file_location(fullname, origin, loader=(self.shared if root == self.source and self.shared else self.loader)(fullname, str(file)), submodule_search_locations=[str(shown)] if file == package else None)
        return None


class Cached(importlib.machinery.SourceFileLoader):
    """Keeps the bytecode of the shared source beside it, also in a process that writes no bytecode."""

    def get_code(self, fullname):
        saved, sys.dont_write_bytecode = sys.dont_write_bytecode, False
        try:
            return super().get_code(fullname)
        finally:
            sys.dont_write_bytecode = saved


def chain():
    folders = [os.path.abspath(folder or ".") for folder in sys.path]
    for folder in folders[folders.index(HERE) + 1 if HERE in folders else 0:]:
        other = os.path.join(folder, "sitecustomize.py")
        if os.path.isfile(other) and folder != HERE:
            with open(other, encoding="utf-8") as handle:
                exec(compile(handle.read(), other, "exec"), {"__name__": "sitecustomize", "__file__": other})
            return


if __name__ == "sitecustomize":
    if os.environ.get(SOURCE):
        Finder.shared = Cached
        sys.meta_path.insert(0, Finder(source=os.environ[SOURCE]))
    chain()
