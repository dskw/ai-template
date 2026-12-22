import ast
import re
import shlex
import sys

from tools._lib import ROOT, Fail, fail, main, split_row
from tools.setup_archive import LOCK, lock, owner, validate_path, version

FOLDER = "tools/migrations/"
NAME = re.compile(r"tools/migrations/(\d+\.\d+\.\d+)\.(py|md)")
# no project runs an older release, so no chain starts below this version
OLDEST = "4.0.0"
# the byte budget of one instruction file
MAX_INSTRUCTIONS = 4096
HEADER = ["Step", "Condition", "Action", "Verification"]
FUNCTIONS = ("check", "apply")
OWNERS = ("project", "mixed", "")


def versions(files):
    """The migrations in `files`, a map of a path to its bytes: one `{"py": bytes, "md": bytes}` per version."""
    found = {}
    for name in files:
        if not name.startswith(FOLDER):
            continue
        match = NAME.fullmatch(name)
        if not match:
            fail(f"{name}: expected {FOLDER}X.Y.Z.py or {FOLDER}X.Y.Z.md")
        found.setdefault(version(match[1]), {})[match[2]] = files[name]
    return dict(sorted(found.items()))


def installed(root):
    folder = root / FOLDER
    return {FOLDER + path.name: path.read_bytes() for path in sorted(folder.iterdir()) if path.is_file()} if folder.is_dir() else {}


def chain(files, start, target):
    """Each migration above `start` and above OLDEST up to `target` in version order, as (number, script, instructions)."""
    low, high = max(version(start), version(OLDEST)), version(target)
    return [(".".join(map(str, key)), item.get("py"), item.get("md")) for key, item in versions(files).items() if low < key <= high]


def declared(number, data):
    """The MOVED map and the REMOVED paths of a script, read as data without running it."""
    name = f"{FOLDER}{number}.py"
    try:
        tree = ast.parse(data.decode("utf-8"))
    except (SyntaxError, ValueError) as error:
        fail(f"{name}: {error}")
    values, functions = {}, {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name) and node.targets[0].id in ("MOVED", "REMOVED"):
            try:
                values[node.targets[0].id] = ast.literal_eval(node.value)
            except ValueError:
                fail(f"{name}: {node.targets[0].id} must be a literal")
        elif isinstance(node, ast.FunctionDef):
            functions[node.name] = len(node.args.args)
    for node in ast.walk(tree):
        modules = [alias.name for alias in node.names] if isinstance(node, ast.Import) else [node.module or "."] if isinstance(node, ast.ImportFrom) else []
        if any(module.split(".")[0] not in sys.stdlib_module_names for module in modules):
            fail(f"{name}: a migration imports the standard library only")
    moved, removed = values.get("MOVED"), values.get("REMOVED")
    if not isinstance(moved, dict) or not isinstance(removed, (list, tuple)) or any(functions.get(key) != 1 for key in FUNCTIONS):
        fail(f"{name}: expected MOVED = {{...}}, REMOVED = [...], check(root) and apply(root)")
    for path in (*moved, *moved.values(), *removed):
        validate_path(path)
    if set(moved) & (set(moved.values()) | set(removed)) or len(set(moved.values())) != len(moved):
        fail(f"{name}: a path is the source or the target of one change only")
    return moved, tuple(removed)


def steps(number, data):
    """The rows of an instruction file as (step, condition, action, command). The file holds a title and one table."""
    name = f"{FOLDER}{number}.md"
    if len(data) > MAX_INSTRUCTIONS:
        fail(f"{name}: {len(data)} bytes exceed the budget of {MAX_INSTRUCTIONS}")
    lines = data.decode("utf-8").splitlines()
    if lines[:2] != [f"# Migration {number}", ""] or len(lines) < 5 or split_row(lines[2]) != HEADER or set(lines[3]) - set("|-"):
        fail(f"{name}: expected the title '# Migration {number}' and one table {' | '.join(HEADER)}")
    rows = []
    for index, line in enumerate(lines[4:], 1):
        cells = split_row(line) if line.startswith("|") else []
        command = re.fullmatch(r"`(python -m tools\.\w[^`]*)`", cells[3]) if len(cells) == 4 else None
        if not command or cells[0] != str(index) or not cells[1] or not cells[2]:
            fail(f"{name}: row {index} needs the step {index}, a condition, an action and one `python -m tools.<name>` command")
        rows.append((cells[0], cells[1], cells[2], shlex.split(command[1])[1:]))
    return rows


def paths(found, old_rules, new_rules):
    """The moves and removals of a chain: the first source of each target that it moves, each path that leaves its
    place, and the first source of each path that it removes."""
    origin, gone, dropped = {}, set(), {}
    for number, script, _ in found:
        if not script:
            continue
        moved, removed = declared(number, script)
        for path in (*moved, *moved.values(), *removed):
            if owner(old_rules, path) not in OWNERS or owner(new_rules, path) not in OWNERS:
                fail(f"{FOLDER}{number}.py: {path} is no project file and no mixed file")
        for source, target in moved.items():
            origin[target] = origin.pop(source, source)
        for path in removed:
            dropped[path] = origin.pop(path, path)
        gone.update(moved, removed)
    return origin, gone - origin.keys(), dropped


def load(number, data):
    scope = {"__name__": f"migration_{number.replace('.', '_')}"}
    exec(compile(data, f"{FOLDER}{number}.py", "exec"), scope)
    return scope


def open_changes(root, number, data):
    """Each change that `apply` of this script would still make in `root`."""
    moved, removed = declared(number, data)
    lines = [f"move {source} -> {target}" for source, target in moved.items() if (root / source).is_file()]
    lines += [f"remove {path}" for path in removed if (root / path).is_file()]
    return lines + [str(line) for line in load(number, data)["check"](root)]


def prune(root, folder):
    while folder != root and not any(folder.iterdir()):
        folder.rmdir()
        folder = folder.parent


def apply(root, number, data):
    """Moves and removes the declared paths, runs the script and fails when a change stays open. Safe to repeat."""
    moved, removed = declared(number, data)
    for source, target in moved.items():
        old, new = root / source, root / target
        if not old.is_file():
            continue
        if new.exists() and (not new.is_file() or new.read_bytes() != old.read_bytes()):
            fail(f"migration {number}: {source} and {target} both exist")
        new.parent.mkdir(parents=True, exist_ok=True)
        old.replace(new)
        prune(root, old.parent)
    for path in removed:
        if (root / path).is_file():
            (root / path).unlink()
            prune(root, (root / path).parent)
    load(number, data)["apply"](root)
    left = open_changes(root, number, data)
    if left:
        fail(f"migration {number} left open changes:\n" + "\n".join(left))


def preview(root, found, trusted, edited=()):
    """The lines of `diff`: each declared change on the tree that the earlier versions leave, each script change of a
    trusted ZIP and each instruction step. `edited` names each path to remove that holds local content."""
    lines, added, taken = [], {}, set()

    def source(path):
        """The file of today that stands at `path` when this version runs, or None."""
        return added.get(path) or (path if path not in taken and (root / path).is_file() else None)

    for number, script, text in found:
        if script:
            moved, removed = declared(number, script)
            for old, new in moved.items():
                first, other = source(old), source(new)
                if first:
                    differs = other and (root / other).read_bytes() != (root / first).read_bytes()
                    lines.append(f"migration {number}: move {old} -> {new}" + (" (conflict: the target exists)" if differs else ""))
                    taken.add(old)
                    added.pop(old, None)
                    added[new] = first
            for path in removed:
                first = source(path)
                if first:
                    lines.append(f"migration {number}: remove {path}" + (" (local content)" if first in edited else ""))
                    taken.add(path)
                    added.pop(path, None)
            if trusted:
                lines += [f"migration {number}: {line}" for line in load(number, script)["check"](root)]
        if text:
            lines += [f"instructions {number} step {step}: {condition} {action}" for step, condition, action, _ in steps(number, text)]
    return lines


def with_pending(data, number):
    """The lock `data` with the pending field set to `number`, or without the field for None."""
    lines = [line for line in data.decode("utf-8").splitlines() if not line.startswith("pending = ")]
    return ("\n".join(lines + ([f'pending = "{number}"'] if number else [])) + "\n").encode()


def lint_errors(root=ROOT):
    """The format errors of each installed migration file."""
    errors = []
    try:
        found = versions(installed(root))
    except Fail as error:
        return [str(error)]
    for key, item in found.items():
        number = ".".join(map(str, key))
        for suffix, parse in (("py", declared), ("md", steps)):
            try:
                if suffix in item:
                    parse(number, item[suffix])
            except (Fail, ValueError) as error:
                errors.append(str(error) if isinstance(error, Fail) else f"{FOLDER}{number}.{suffix}: {error}")
    return errors


def run(args):
    if args == ["selftest"]:
        from tools.migrate_test import selftest

        return selftest()
    if args not in (["check"], ["apply"]):
        fail("usage: python -m tools.migrate check | apply | selftest")
    errors = lint_errors()
    if errors:
        fail("\n".join(errors))
    data = (ROOT / LOCK).read_bytes() if (ROOT / LOCK).is_file() else None
    if args == ["apply"] and data is None:
        fail(f"apply needs an installation with {LOCK}")
    target = lock(data)["version"] if data else None
    left = []
    for key, item in versions(installed(ROOT)).items():
        number = ".".join(map(str, key))
        if "py" not in item or key <= version(OLDEST) or (target and key > version(target)):
            continue
        if args == ["apply"]:
            apply(ROOT, number, item["py"])
        left += [f"migration {number}: {line}" for line in open_changes(ROOT, number, item["py"])]
    if left:
        fail("\n".join(left))
    print("migrations ok")


if __name__ == "__main__":
    main(run)
