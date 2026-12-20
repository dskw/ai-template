import argparse
import datetime
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import unquote

from tools._lib import (
    PROJECT_FILE, ROOT, Fail, fail, load_project, main, read, read_meta, table_lines, text_errors, today, tree_files, write_meta,
)

HOME = ROOT / "experiments"
INDEX = HOME / "EXPERIMENTS.md"
FOLDER = re.compile(r"(EXP[0-9]{3,})-[a-z0-9]+(?:-[a-z0-9]+)*")
INDEX_ROW = re.compile(rf"\| (EXP[0-9]{{3,}}) \| \[[^][|]+\]\({FOLDER.pattern}/PROJECT\.md\) \| \*\*(?:active|paused|closed)\*\* \| [^|]+ \|\n")
SECTIONS = ("Question", "Approach", "Prerequisites", "Build and run", "Criteria", "Findings", "Limitations", "Conclusion", "Adoption")
FIELDS = ("id", "status", "created", "closed", "title", "summary", "outcome", "build", "debug_reason")
LINK = re.compile(r"\]\(([^)]+)\)")
DURABLE = ("src/", "assets/", "tools/", "results/")


def safe(path):
    if not path.is_relative_to(ROOT) or ".." in path.parts or path.resolve() != path:
        fail(f"unsafe experiment path: {path}")
    if os.path.lexists(path):
        info = path.lstat()
        if (getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
                or not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode) and info.st_nlink == 1)):
            fail(f"unsafe experiment path: {path}")
    return path


def inventory(folder, hashes=False):
    entries = {}

    def visit(path):
        for item in sorted(path.iterdir()):
            safe(item)
            name = item.relative_to(folder).as_posix()
            if item.is_dir():
                entries[name] = None
                visit(item)
            elif hashes:
                with item.open("rb") as handle:
                    entries[name] = hashlib.file_digest(handle, "sha256").hexdigest()
            else:
                entries[name] = item.stat().st_size

    visit(safe(folder))
    return entries


def publish(folder, path, text):
    if safe(path).is_file() and read(path) == text:
        return
    tmp = safe(folder / "tmp") if folder else safe(HOME)
    created = folder is not None and not tmp.exists()
    tmp.mkdir(exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=tmp, delete=False) as handle:
        handle.write(text.encode("utf-8"))
    os.replace(handle.name, path)
    if created and not any(tmp.iterdir()):
        tmp.rmdir()


def line(value):
    if not isinstance(value, str) or not value.isprintable() or text_errors(value, "sentence"):
        fail(f"expected a short plain text line: {value!r}")
    return value


def validate(folder, meta, text):
    name = folder / "PROJECT.md"
    if set(meta) != set(FIELDS) or not all(isinstance(value, str) for value in meta.values()):
        fail(f"{name}: expected fields {', '.join(FIELDS)}")
    if meta["id"] != folder.name.split("-")[0] or meta["status"] not in ("active", "paused", "closed"):
        fail(f"{name}: invalid id or status")
    for field in ("title", "summary"):
        line(meta[field])
    if "[" in meta["title"] or "]" in meta["title"]:
        fail(f"{name}: use a title without brackets")
    closed = meta["status"] == "closed"
    if (not closed and any(meta[k] for k in ("closed", "outcome", "build", "debug_reason"))
            or closed and not (meta["closed"] and line(meta["outcome"]))):
        fail(f"{name}: inconsistent closure fields")
    if datetime.date.fromisoformat(meta["created"]) > datetime.date.fromisoformat(meta["closed"] or today()):
        fail(f"{name}: invalid dates")
    if bool(meta["debug_reason"]) != meta["build"].startswith("debug/"):
        fail(f"{name}: a debug build requires a reason")
    if meta["debug_reason"]:
        line(meta["debug_reason"])
    build = meta["build"]
    if build and (not re.fullmatch(r"(?:debug|release)/[^:\\\n]+", build) or set(build.split("/")) & {"", ".", ".."}):
        fail(f"{name}: select release/ENTRY or debug/ENTRY")
    for title in SECTIONS:
        values = re.findall(rf"^## {re.escape(title)}\n(.*?)(?=^## |\Z)", text, re.M | re.S)
        if len(values) != 1 or closed and values[0].strip() in ("", "Pending"):
            fail(f"{name}: complete {title}")
        if closed and title == "Question" and values[0].strip() == meta["summary"]:
            fail(f"{name}: summarize the result")


def projects():
    result = {}
    if safe(HOME).exists():
        safe(INDEX)
        for folder in sorted(HOME.iterdir()):
            if not (match := FOLDER.fullmatch(folder.name)):
                continue
            key = match[1]
            if key in result or key != f"EXP{int(key[3:]):03d}" or key == "EXP000":
                fail(f"duplicate or invalid experiment id {key}")
            document = safe(safe(folder) / "PROJECT.md")
            text = read(document)
            meta = read_meta(text, document)
            validate(folder, meta, text)
            result[key] = (folder, meta, text)
    return result


def index(records):
    rows = [{"ID": key, "Title": f"[{meta['title']}]({folder.name}/PROJECT.md)", "Status": meta["status"], "Summary": meta["summary"]}
            for key, (folder, meta, _) in records.items()]
    return "\n".join(["# Experiments", "", *table_lines(["ID", "Title", "Status", "Summary"], rows), ""])


def current_index(allow_authored=False):
    if not safe(INDEX).exists():
        return None
    text = read(INDEX)
    header = index({})
    if text.startswith(header) and all((match := INDEX_ROW.fullmatch(row)) and match[1] == match[2]
                                       for row in text[len(header):].splitlines(keepends=True)):
        return text
    if not allow_authored:
        fail(f"{INDEX}: refusing to replace an authored file")


def save(folder, meta, text):
    validate(folder, meta, text)
    fields = {k: json.dumps(v) if k in ("summary", "title", "outcome", "debug_reason", "build") and v else v for k, v in meta.items()}
    publish(folder, folder / "PROJECT.md", write_meta(text, fields))
    publish(folder, INDEX, index(projects()))


def links(folder, text):
    for ref in LINK.findall(text):
        if ref.startswith(("https://", "http://", "#")):
            continue
        name = unquote(ref.split("#")[0])
        if "\\" in name or ":" in name or name.startswith("/"):
            fail(f"unsafe experiment link: {ref}")
        target = folder
        for part in name.split("/"):
            target = safe(target.parent if part == ".." else target / part)
        yield target


def evidence(folder, text, kept):
    sources = set(links(folder, text))
    for path in sources:
        if not path.exists() or path.is_relative_to(folder) and path.relative_to(folder).as_posix() not in kept:
            fail(f"missing retained link: {path}")
    for name in kept:
        if name.startswith(("tools/", "results/")) and (folder / name).is_file() and folder / name not in sources:
            fail(f"link and describe {name} in PROJECT.md or select --remove")


def command(folder, program, sandbox, args=(), verify=False, preview=False):
    scratch = safe(folder / "tmp")
    root = folder / "build" if verify else folder
    inputs = root if verify else ROOT
    if sandbox:
        adapter = Path(sandbox)
        if not adapter.is_absolute() or not adapter.is_file() or adapter.resolve().is_relative_to(HOME):
            fail("use an absolute path to a verified sandbox outside experiments")
        probe = subprocess.run([adapter, "--experiment-probe"], capture_output=True)
        if probe.returncode or probe.stdout.strip() != b"experiment-sandbox-v1":
            fail(f"incompatible experiment sandbox: {adapter}")
        cmd = [adapter, scratch, inputs, program]
    elif program.suffix == ".py":
        cmd = [sys.executable, "-I", "-B", "-S", Path(__file__).with_name("experiment_worker.py"), scratch, root, inputs, program]
    else:
        fail(f"cannot isolate {program} without --sandbox")
    if preview:
        return
    scratch.mkdir(exist_ok=True)
    env = {k: os.environ[k] for k in ("PATH", "SystemRoot", "WINDIR", "LANG", "LC_ALL") if k in os.environ}
    for key in ("TMP", "TEMP", "TMPDIR", "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "XDG_CACHE_HOME", "XDG_CONFIG_HOME",
                "XDG_DATA_HOME", "XDG_STATE_HOME", "PIP_CACHE_DIR", "CARGO_HOME", "CARGO_TARGET_DIR", "NUGET_PACKAGES", "EXPERIMENT_TMP"):
        env[key] = str(scratch)
    env.update(EXPERIMENT_ROOT=str(root), EXPERIMENT_INPUTS=str(inputs), PYTHONDONTWRITEBYTECODE="1")
    if subprocess.run([*cmd, *args], cwd=scratch, env=env).returncode:
        fail(f"experiment command failed: {program}")


def subtree(entries, root):
    return {name for name in entries if name == root or name.startswith(root + "/")}


def retained(folder, entries, meta, text):
    package = subtree(entries, "build")
    if package:
        build = meta["build"]
        variant = build.partition("/")[0]
        if entries.get(f"build/{build}") is None or package != {"build"} | subtree(package, "build/" + variant):
            fail(f"{folder}: expected exactly one {variant or 'selected'} build")
    for name in sorted(set(entries) - {"PROJECT.md"} - package):
        if not (name + "/").startswith(DURABLE):
            fail(f"decide what to do with {name} before close")
    evidence(folder, text, entries)


def remove(folder, paths):
    for name in sorted(paths, reverse=True):
        target = safe(folder / name)
        if target.is_dir():
            target.rmdir()
        else:
            target.unlink()


def close(records, options):
    folder, meta, text = records[options.id]
    meta.update(status="closed", closed=today(), outcome=options.outcome, build=options.build, debug_reason=options.debug_reason)
    validate(folder, meta, text)
    entries = inventory(folder, hashes=True)
    stage, discard = set(), set()
    for name in options.remove:
        if name == "PROJECT.md" or name not in entries:
            fail(f"expected a disposable file or folder of {folder.name}: {name}")
        discard.update(subtree(entries, name))
    if options.build:
        variant = options.build.partition("/")[0]
        stage = subtree(entries, f"tmp/{variant}")
        if stage and (subtree(entries, "build") - {"build"} - discard or stage & discard):
            fail("resolve conflicting staged and retained files before close")
    discard.update(subtree(entries, "tmp") - stage)
    moved = discard | stage
    expected = {name: data for name, data in entries.items() if name not in moved}
    if stage:
        expected["build"] = None
        expected.update({"build/" + name[4:]: entries[name] for name in stage})
    if options.build:
        if expected.get("build/" + options.build) is None:
            fail(f"missing staged entry: {options.build}")
        command(folder, folder / "build" / options.build, options.sandbox, verify=True, preview=True)
    retained(folder, expected, meta, text)
    for other, _, body in records.values():
        for path in links(other, body):
            if path.is_relative_to(folder) and path.relative_to(folder).as_posix() in moved:
                fail(f"{other.name} references {path}")
    base = json.dumps([entries, meta, sorted(discard), options.sandbox], sort_keys=True)
    token = hashlib.sha256(base.encode("utf-8")).hexdigest()
    if not options.apply:
        for name in sorted(entries):
            action = "remove" if name in discard else "keep"
            if name in stage:
                action = f"stage as build/{name[4:]}"
            print(f"{action}  {name}")
        print(f"--apply {token}")
        return
    if options.apply != token:
        fail("the preview changed, preview again")
    if stage:
        retired = subtree(discard, "build")
        remove(folder, retired)
        discard -= retired
        (folder / "build").mkdir(exist_ok=True)
        (folder / "tmp" / variant).rename(folder / "build" / variant)
    remove(folder, discard)
    if options.build:
        command(folder, folder / "build" / options.build, options.sandbox, verify=True)
        tmp = safe(folder / "tmp")
        remove(tmp, inventory(tmp))
        tmp.rmdir()
    if inventory(folder, hashes=True) != expected:
        fail("retained files changed during cleanup")
    evidence(folder, text, expected)
    save(folder, meta, text)


def dependencies(files):
    if not PROJECT_FILE.exists():
        return []
    project = load_project()
    folders = list(project.get("code_folders", [])) + [project.get("project_tools", "tools")]
    for language in project.get("language", []):
        folders.extend(language.get("source", []) + language.get("tests", []))
    roots = tuple(value.rstrip("/") + "/" for value in folders if value and value != "tools")
    errors = []
    pattern = re.compile(rb"\bexperiments(?:[\\/]+EXP\d+-|\.EXP\d+|[\\/][^ \r\n]*[\\/]tools[\\/])", re.I)
    for name in (tree_files() if files is None else files):
        if name == "tools/project.toml" or name.startswith(roots) and not name.endswith(".md"):
            path = ROOT / name
            if path.is_file() and pattern.search(path.read_bytes()):
                errors.append(f"{name}: promote experiment code through project work before use")
    if project.get("project_tools") == "experiments" or any(name.startswith("experiments/") for name in roots):
        errors.append("tools/project.toml: experiment folders cannot be production bindings")
    return errors


def check_errors(files=None):
    try:
        records = projects()
        current = current_index(allow_authored=not records)
        if (records or current is not None) and current != index(records):
            fail("stale experiments/EXPERIMENTS.md, run python -m tools.experiment index")
        for folder, meta, text in records.values():
            if meta["status"] == "closed":
                retained(folder, inventory(folder), meta, text)
        return dependencies(files)
    except (OSError, ValueError, Fail) as error:
        return [str(error)]


def execute(options):
    action = options.action
    if action == "selftest":
        from tools.experiment_test import selftest

        return selftest()
    if action == "check":
        if errors := check_errors():
            fail("\n".join(errors))
        return
    records = projects()
    if action == "list":
        print(index(records), end="")
        return
    if action != "run":
        current = current_index()
    if action == "index":
        expected = index(records)
        before = set((current or "").splitlines())
        rows = expected.removeprefix(index({})).splitlines()
        changed = (record[0] for record, row in zip(records.values(), rows) if row not in before)
        publish(next(changed, None), INDEX, expected)
        return
    if action == "create":
        if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", options.slug):
            fail("use a short lowercase name with hyphens")
        key = f"EXP{max((int(key[3:]) for key in records), default=0)+1:03d}"
        folder = HOME / f"{key}-{options.slug}"
        meta = dict.fromkeys(FIELDS, "")
        meta.update(id=key, status="active", created=today(), title=line(options.title), summary=line(options.question))
        text = f"---\n---\n# {key} {options.title}\n"
        for section in SECTIONS:
            text += f"\n## {section}\n{options.question if section == 'Question' else 'Pending'}\n"
        validate(folder, meta, text)
        folder.mkdir(parents=True)
        save(folder, meta, text)
        print(folder.relative_to(ROOT).as_posix())
        return
    if options.id not in records:
        fail(f"unknown experiment: {options.id}")
    folder, meta, text = records[options.id]
    status = meta["status"]
    if action == "close" and status == "closed":
        publish(folder, INDEX, index(records))
        return
    if status != ("paused" if action == "resume" else "active"):
        fail(f"cannot {action} a {status} experiment")
    if action in ("pause", "resume"):
        meta["status"] = "paused" if action == "pause" else "active"
        save(folder, meta, text)
    elif action == "close":
        close(records, options)
    else:
        if not options.program.startswith(("tools/", "src/", "tmp/")) or inventory(folder).get(options.program) is None:
            fail(f"expected a local experiment program: {options.program}")
        command(folder, folder / options.program, options.sandbox, options.args)


EXAMPLES = """examples:
  python -m tools.experiment create sample "Compare samples" "Which option uses less memory?"
  python -m tools.experiment list
  python -m tools.experiment run EXP001 tools/compare.py
  python -m tools.experiment pause EXP001
  python -m tools.experiment resume EXP001
  python -m tools.experiment index
  python -m tools.experiment check
  python -m tools.experiment close EXP001 --outcome "Inconclusive" --remove tools/scratch.py
  python -m tools.experiment close EXP002 --outcome "Lower peak memory" --build release/demo.py
  Repeat a close command with --apply DIGEST from its preview.

sandbox: --sandbox ABSOLUTE_PATH runs WRITABLE_TMP READABLE_INPUTS PROGRAM [ARGS] without a shell.
  The launcher prints experiment-sandbox-v1 for --experiment-probe and exits 0 without writes."""


def run(args):
    parser = argparse.ArgumentParser(
        prog="python -m tools.experiment", epilog=EXAMPLES, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="action", required=True)
    for name in ("list", "index", "check", "selftest"):
        commands.add_parser(name)
    create = commands.add_parser("create")
    for field in ("slug", "title", "question"):
        create.add_argument(field)
    for action in ("pause", "resume", "run", "close"):
        sub = commands.add_parser(action)
        sub.add_argument("id")
        if action in ("run", "close"):
            sub.add_argument("--sandbox")
        if action == "run":
            sub.add_argument("program")
            sub.add_argument("args", nargs=argparse.REMAINDER)
        if action == "close":
            sub.add_argument("--outcome", required=True)
            sub.add_argument("--build", default="")
            sub.add_argument("--debug-reason", default="")
            sub.add_argument("--remove", action="append", default=[])
            sub.add_argument("--apply")
    try:
        execute(parser.parse_args(args))
    except (OSError, ValueError) as error:
        fail(f"experiment: {error}")


if __name__ == "__main__":
    main(run)
