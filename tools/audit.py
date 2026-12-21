"""Audit of the whole code: lists each source file, hands out batches to reviewer agents and proves that a reviewer
read each file whole in its current state.

`start` lists the source files in the audit folder of the main repository. `next` hands out the next batch of files.
`record` without a file is the hook entry after a read of an agent; `record <file>` records a whole read for a
provider without that hook. `check` fails while a listed file has no whole read of its current state, or a batch has
no problems file in the problem format."""

import hashlib
import json
import re
import shutil
import tempfile
from pathlib import Path

from tools._lib import ROOT, any_match, fail, hook_input, load_project, main, main_root, read, require_main, tree_files, write

FOLDER = Path("docs") / "milestones" / "tmp" / "audit"
# a batch of this many bytes of source leaves room in the context of one agent for the rules and its findings
BATCH_BYTES = 150_000
# the lines that a read tool returns without a limit
READ_LINES = 2000
KEYS = {"source": "a list of folders", "exclude": "a list of folders or globs", "patterns": "a list of review patterns"}


def binding_errors(project):
    table = project.get("audit", {})
    if not isinstance(table, dict):
        return ["tools/project.toml: [audit] holds source, exclude and patterns"]
    found = [f"tools/project.toml: [audit] has the unknown key {key}" for key in sorted(set(table) - set(KEYS))]
    for key, meaning in KEYS.items():
        value = table.get(key, [])
        if not (isinstance(value, list) and all(isinstance(item, str) and item.strip() for item in value)):
            found.append(f"tools/project.toml: [audit] {key} must be {meaning}")
        elif key == "source":
            found += [f"tools/project.toml: [audit] the source folder {folder} does not exist" for folder in value if not (ROOT / folder).is_dir()]
    return found


def inside(name, folder):
    return name.startswith(folder.rstrip("/") + "/") or any_match(name, [folder])


def source_files(project, names):
    """The files of `names` with an extension of a language binding, in a source folder of [audit] or of the languages,
    and outside each excluded folder."""
    table = project.get("audit", {})
    languages = project.get("language", [])
    folders = table.get("source") or [folder for entry in languages for folder in entry.get("source", [])]
    extensions = tuple(extension for entry in languages for extension in entry.get("extensions", []))
    exclude = table.get("exclude", [])
    return [
        name
        for name in names
        if extensions and name.endswith(extensions) and any(inside(name, folder) for folder in folders) and not any(inside(name, folder) for folder in exclude)
    ]


def merge(ranges):
    result = []
    for first, last in sorted(ranges):
        if result and first <= result[-1][1] + 1:
            result[-1][1] = max(result[-1][1], last)
        else:
            result.append([first, last])
    return result


def read_range(data):
    """The path and the first and last line of a read tool call. An offset is the first line, counted from 1."""
    values = data.get("tool_input") or data.get("args") or {}
    name = next((values[key] for key in ("file_path", "filePath", "path") if isinstance(values.get(key), str)), None)
    offset, limit = values.get("offset"), values.get("limit")
    first = max(offset, 1) if isinstance(offset, int) else 1
    count = limit if isinstance(limit, int) and limit > 0 else READ_LINES
    return name, first, first + count - 1


class Audit:
    def __init__(self, root):
        self.root = Path(root)
        self.folder = self.root / FOLDER
        self.list_file = self.folder / "files.txt"

    def started(self):
        return self.list_file.is_file()

    def listed(self):
        return read(self.list_file).split("\n")[:-1] if self.started() else []

    def batches(self):
        return {path.stem: read(path).split("\n")[:-1] for path in sorted((self.folder / "batches").glob("*.txt"))}

    def handed(self):
        return {name for names in self.batches().values() for name in names}

    def problems_file(self, batch):
        return self.folder / "problems" / f"{batch}.md"

    def record_file(self, name):
        return self.folder / "records" / f"{name}.json"

    def begin(self, names):
        write(self.list_file, "".join(f"{name}\n" for name in names))

    def relative(self, name):
        path = Path(name) if Path(name).is_absolute() else self.root / name
        try:
            return path.resolve().relative_to(self.root.resolve()).as_posix()
        except ValueError:
            return None

    def state(self, name):
        data = (self.root / name).read_bytes()
        return {"size": len(data), "hash": hashlib.sha256(data).hexdigest(), "lines": len(data.splitlines())}

    def stored(self, name):
        path = self.record_file(name)
        return json.loads(read(path)) if path.is_file() else None

    def whole(self, name, state):
        record = self.stored(name)
        if not record or (record["size"], record["hash"]) != (state["size"], state["hash"]):
            return False
        return state["lines"] == 0 or record["ranges"] == [[1, state["lines"]]]

    def hand_out(self, missing=False, budget=BATCH_BYTES):
        """The id and the files of a new batch: files that no batch holds, or with `missing` the files without a whole
        read of their current state. None when no such file is left."""
        handed = self.handed()
        if missing:
            waiting = [name for name in self.listed() if (self.root / name).is_file() and not self.whole(name, self.state(name))]
        else:
            waiting = [name for name in self.listed() if name not in handed and (self.root / name).is_file()]
        names, total = [], 0
        for name in waiting:
            size = (self.root / name).stat().st_size
            if names and total + size > budget:
                break
            names.append(name)
            total += size
        if not names:
            return None
        batch = f"{len(self.batches()) + 1:03d}"
        write(self.folder / "batches" / f"{batch}.txt", "".join(f"{name}\n" for name in names))
        return batch, names, total

    def record(self, name, first=1, last=None, digest=None):
        """Adds the lines from `first` to `last` of a handed out file to its record. A record of an older state of the
        file starts again. False for a file that no batch holds."""
        if name not in self.handed() or not (self.root / name).is_file():
            return False
        state = self.state(name)
        if digest and digest != state["hash"]:
            return False
        record = self.stored(name) or {}
        ranges = record.get("ranges", []) if record.get("hash") == state["hash"] else []
        last = state["lines"] if last is None else min(last, state["lines"])
        if first <= last:
            ranges = merge(ranges + [[first, last]])
        write(self.record_file(name), json.dumps({**state, "ranges": ranges}) + "\n")
        return True

    def open_items(self):
        found = []
        for name in self.listed():
            if not (self.root / name).is_file():
                found.append(f"{name}: the file is gone, run python -m tools.audit start --new")
                continue
            state = self.state(name)
            record = self.stored(name)
            if self.whole(name, state):
                continue
            if record is None:
                found.append(f"{name}: no read is recorded")
            elif (record["size"], record["hash"]) != (state["size"], state["hash"]):
                found.append(f"{name}: the file changed after its read")
            else:
                found.append(f"{name}: only a part of the file is read")
        for batch in self.batches():
            path = self.problems_file(batch)
            if not path.is_file():
                found.append(f"batch {batch}: the problems file is missing")
            else:
                found += [f"batch {batch}: {error}" for error in problems_errors(read(path))]
        return found


SEVERITIES = ("Important", "Nit", "Pre-existing")


def problems_errors(text):
    """The errors of a problems file of a reviewer: its first line is the count `<count> problems`, and each problem
    follows as one block in the problem format of docs/rulesets/REVIEW_RULES.md. `0 problems` alone is the line of no problem."""
    from tools import step_close

    lines = [line.strip() for line in text.splitlines() if line.strip()]
    count = re.fullmatch(r"(\d+) problems?", lines[0]) if lines else None
    if not count:
        return ["the first line is not the count of the form '<count> problems'"]
    blocks, errors = step_close.problem_blocks(text)
    if int(count.group(1)) != len(blocks):
        errors.append(f"the count line names {count.group(1)} problems, the file holds {len(blocks)} problem blocks")
    for number, cells in enumerate(blocks, 1):
        errors += [f"block {number}: the cell {name} is missing" for name in step_close.BLOCK_CELLS if not cells.get(name)]
        errors += [f"block {number}: {error}" for name, value in cells.items() if (error := step_close.line_error(value, name))]
        if cells.get("Severity") and cells["Severity"] not in SEVERITIES:
            errors.append(f"block {number}: the severity {cells['Severity']} is not one of {', '.join(SEVERITIES)}")
    return errors


def patterns():
    return load_project().get("audit", {}).get("patterns", [])


def start(args):
    require_main()
    audit = Audit(ROOT)
    if args == ["--new"] and audit.folder.exists():
        shutil.rmtree(audit.folder)
    elif args:
        fail("usage: python -m tools.audit start [--new]")
    if audit.started():
        print(f"audit in progress: {len(audit.listed())} files, {len(audit.batches())} batches handed out. Continue with next, or start again with start --new")
        return
    names = source_files(load_project(), tree_files())
    if not names:
        fail("no source file found: check [[language]] and [audit] in tools/project.toml")
    audit.begin(names)
    total = sum((ROOT / name).stat().st_size for name in names)
    print(f"listed {len(names)} source files with {total} bytes in {audit.list_file.relative_to(ROOT).as_posix()}")


def hand_out(args):
    require_main()
    if args not in ([], ["--missing"]):
        fail("usage: python -m tools.audit next [--missing]")
    audit = Audit(ROOT)
    if not audit.started():
        fail("no audit is in progress, run python -m tools.audit start")
    batch = audit.hand_out(missing=bool(args))
    if batch is None:
        print("no file is left to hand out, run python -m tools.audit check")
        return
    batch, names, total = batch
    print(f"batch {batch}: {len(names)} files with {total} bytes")
    print(f"problems file: {audit.problems_file(batch).relative_to(ROOT).as_posix()}")
    print("files:")
    for name in names:
        print(f"- {name}")
    print("audit patterns:")
    for pattern in patterns() or ["none"]:
        print(f"- {pattern}")


def delivery(audit, name):
    relative = audit.relative(name)
    if relative not in audit.handed():
        fail("Read a file of the current audit batch")
    raw = (audit.root / relative).read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    return digest, f"BEGIN {digest} {relative}\n{raw.decode('utf-8')}\nEND {digest}"


def show_file(args):
    if len(args) != 1:
        fail("Pass one file of the current batch")
    print(delivery(Audit(main_root()), args[0])[1])


def delivered(args):
    record_delivery(Audit(main_root()), hook_input())


def record_delivery(audit, data):
    if data.get("agent_type") != "reviewer":
        return
    response = data.get("tool_response")
    if not isinstance(response, dict) or response.get("exit_code") != 0 or response.get("truncated") or response.get("session_id") is not None:
        return
    output = response.get("output") or response.get("stdout")
    if not isinstance(output, str) or not output.startswith("BEGIN "):
        return
    name = output.split("\n", 1)[0].split(" ", 2)[-1]
    if name in audit.handed():
        digest, expected = delivery(audit, name)
        if output in (expected, expected + "\n"):
            audit.record(name, digest=digest)


def record(args):
    if not args:
        return record_hook()
    audit = Audit(main_root())
    for name in args:
        relative = audit.relative(name)
        if relative is None or not audit.record(relative):
            fail(f"{name}: no batch of the audit holds this file")
        state = audit.state(relative)
        print(f"recorded {relative}: {state['size']} bytes, hash {state['hash'][:12]}")


def record_hook():
    data = hook_input()
    audit = Audit(main_root())
    if not audit.started():
        return 0
    name, first, last = read_range(data)
    relative = audit.relative(name) if name else None
    if relative:
        audit.record(relative, first, last)
    return 0


def check(args):
    if args:
        fail("usage: python -m tools.audit check")
    audit = Audit(main_root())
    if not audit.started():
        fail("no audit is in progress, run python -m tools.audit start")
    found = audit.open_items()
    if found:
        shown = found[:50] + ([f"and {len(found) - 50} more"] if len(found) > 50 else [])
        fail("audit incomplete:\n" + "\n".join(shown))
    print(f"audit complete: {len(audit.listed())} files read whole in their current state, {len(audit.batches())} batches with a problems file")


def selftest():
    failures, checks = [], []

    def expect(title, condition):
        checks.append(title)
        if not condition:
            failures.append(title)

    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        project = {"language": [{"extensions": [".rs"], "source": ["src"]}], "audit": {"exclude": ["src/gen"]}}
        files = {"src/a.rs": "one\ntwo\nthree\n", "src/b.rs": "".join(f"line {number}\n" for number in range(1, 11)), "src/gen/c.rs": "x\n", "src/d.md": "x\n", "other/e.rs": "x\n"}
        for name, text in files.items():
            write(root / name, text)
        names = source_files(project, sorted(files))
        expect("the list holds the source files outside the excluded folders", names == ["src/a.rs", "src/b.rs"])
        audit = Audit(root)
        audit.begin(names)
        expect("a file of no batch gets no record", not audit.record("src/a.rs"))
        batch, handed, _ = audit.hand_out(budget=10)
        expect("a file over the budget gets a batch alone", (batch, handed) == ("001", ["src/a.rs"]))
        expect("the next batch takes the next file", audit.hand_out()[1] == ["src/b.rs"])
        expect("no file is left after each batch", audit.hand_out() is None)
        found = audit.open_items()
        expect("a missing record fails the check", "src/a.rs: no read is recorded" in found and "src/b.rs: no read is recorded" in found)
        name, first, last = read_range({"tool_name": "Read", "tool_input": {"file_path": str(root / "src" / "b.rs"), "offset": 1, "limit": 4}})
        audit.record(audit.relative(name), first, last)
        output = delivery(audit, "src/a.rs")[1]
        for response in ({"output": output[:-1]}, {"output": output, "truncated": True}, {"output": output, "exit_code": 1}):
            record_delivery(audit, {"agent_type": "reviewer", "tool_response": {"exit_code": 0, **response}})
            expect("incomplete delivery gets no record", audit.stored("src/a.rs") is None)
        record_delivery(audit, {"agent_type": "reviewer", "tool_response": {"exit_code": 0, "output": output}})
        expect("complete output counts", audit.stored("src/a.rs") is not None)
        expect("a read of a part fails the check", "src/b.rs: only a part of the file is read" in audit.open_items())
        name, first, last = read_range({"tool_name": "read", "tool_input": {"filePath": "src/b.rs", "offset": 5}})
        audit.record(audit.relative(name), first, last)
        expect("a batch without a problems file fails the check", audit.open_items() == ["batch 001: the problems file is missing", "batch 002: the problems file is missing"])
        write(audit.problems_file("001"), "The review found no problem.\n")
        write(audit.problems_file("002"), "1 problems\n\nSeverity: Important\nRule: C003\nTopic: reuse\n")
        found = audit.open_items()
        expect("a problems file without the count line fails the check", any(item.startswith("batch 001: the first line") for item in found))
        expect("a problem block without each cell fails the check", "batch 002: block 1: the cell Location is missing" in found)
        block = "Severity: Nit\nRule: C003\nTopic: reuse\nLocation: src/a.rs:1\nTrigger: a copy of b\nClass: src/a.rs\nFix: call b\n"
        write(audit.problems_file("002"), "2 problems\n\n" + block)
        expect("a count line that differs from the blocks fails the check", any("names 2 problems" in item for item in audit.open_items()))
        write(audit.problems_file("001"), "0 problems\n")
        write(audit.problems_file("002"), "1 problems\n\n" + block)
        expect("a complete audit passes the check", audit.open_items() == [])
        write(root / "src" / "a.rs", "one\ntwo\nthree changed\n")
        expect("a changed file after its record fails the check", audit.open_items() == ["src/a.rs: the file changed after its read"])
        expect("the missing hand out takes the changed file", audit.hand_out(missing=True)[1] == ["src/a.rs"])
        audit.record("src/a.rs", 1, 2)
        expect("a read of the old state does not count for the new state", audit.open_items() == ["src/a.rs: only a part of the file is read", "batch 003: the problems file is missing"])
        expect("a path outside the root has no relative name", audit.relative(str(Path(folder).parent / "x.rs")) is None)
    expect("a complete binding passes", binding_errors({"audit": {"exclude": ["a/b"], "patterns": ["A pattern."]}}) == [])
    expect("an unknown key fails", len(binding_errors({"audit": {"folders": []}})) == 1)
    expect("a pattern that is no text fails", len(binding_errors({"audit": {"patterns": [1]}})) == 1)
    if failures:
        fail("audit selftest failed:\n" + "\n".join(failures))
    print(f"audit selftest passed: {len(checks)} checks")


def run(args):
    command, rest = (args[0], args[1:]) if args else ("", [])
    commands = {"start": start, "next": hand_out, "record": record, "read": show_file, "delivered": delivered, "check": check}
    if command == "selftest" and not rest:
        return selftest()
    if command not in commands:
        fail("usage: python -m tools.audit <start [--new]|next [--missing]|read <file>|record [<file> ...]|check|selftest>")
    return commands[command](rest)


if __name__ == "__main__":
    main(run)
