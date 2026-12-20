import hashlib
import io
import re
import stat
import tomllib
import zipfile
import zlib
from pathlib import Path, PureWindowsPath

from tools._lib import fail

LOCK = "tools/setup.lock"
MANIFEST = "tools/setup_manifest.toml"
REPOSITORY = "dskw/ai-template"
OWNERS = ("template", "generated", "mixed", "project", "setup")
MAX_ZIP = 32 * 1024 * 1024
# schema 2 marks a release with migrations: an updater without the migration runner refuses it
LOCK_SCHEMA = 2


def version(value):
    if not isinstance(value, str) or not re.fullmatch(r"(?:0|[1-9][0-9]{0,8})(?:\.(?:0|[1-9][0-9]{0,8})){2}", value):
        fail("expected a stable setup version X.Y.Z")
    return tuple(map(int, value.split(".")))


def metadata(data, name, schemas=(1,)):
    try:
        table = tomllib.loads(data.decode("utf-8"))
    except (ValueError, RecursionError) as error:
        fail(f"{name}: invalid TOML: {error}")
    if type(table.get("schema")) is not int or table["schema"] not in schemas:
        fail(f"{name}: unsupported schema")
    return table


def lock(data):
    table = metadata(data, LOCK, (1, LOCK_SCHEMA))
    version(table.get("version"))
    if "pending" in table:
        version(table["pending"])
    revision = table.get("revision")
    if table.get("repository") != REPOSITORY or not isinstance(revision, str) or not re.fullmatch("[0-9a-f]{40}", revision):
        fail(f"{LOCK}: invalid repository or revision")
    return table


def validate_path(name):
    if not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z0-9_./-]{1,512}", name):
        fail(f"invalid setup path {name!r}")
    for part in name.split("/"):
        if not part or part.endswith(".") or part.casefold() == ".git" or PureWindowsPath(part).is_reserved():
            fail(f"unsafe setup path {name!r}")


def manifest(data):
    rules = metadata(data, MANIFEST)
    if set(rules) != {"schema", *OWNERS}:
        fail(f"{MANIFEST}: invalid ownership tables")
    for group in OWNERS:
        if not isinstance(rules[group], list):
            fail(f"{MANIFEST}: expected a list for {group}")
        for path in rules[group]:
            if not isinstance(path, str):
                fail(f"{MANIFEST}: expected a path for {group}")
            validate_path(path.removesuffix("/"))
    return rules


def owner(rules, path):
    for group in OWNERS:
        for item in rules[group]:
            if path == item or (item.endswith("/") and path.startswith(item)):
                return group
    return ""


def load_zip(path, *, with_checksum=False):
    path = Path(path)
    with path.with_suffix(".sha256").open("rb") as checksum:
        parts = checksum.read(1025).split()
    with path.open("rb") as source:
        data = source.read(MAX_ZIP + 1)
    if len(data) > MAX_ZIP:
        fail(f"{path.name}: ZIP too large")
    digest = hashlib.sha256(data).hexdigest()
    if parts != [digest.encode(), path.name.encode()]:
        fail(f"{path.name}: SHA256 mismatch")
    files, seen = {}, set()
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = archive.infolist()
            if len(entries) > 4096 or sum(entry.file_size for entry in entries) > 3 * MAX_ZIP:
                fail(f"{path.name}: too many files or bytes")
            for entry in entries:
                name = entry.orig_filename.removesuffix("/")
                validate_path(name)
                mode = stat.S_IFMT(entry.external_attr >> 16)
                if name.casefold() in seen or mode not in (0, stat.S_IFDIR if entry.is_dir() else stat.S_IFREG):
                    fail(f"{path.name}: duplicate or unsafe entry {name}")
                seen.add(name.casefold())
                if not entry.is_dir():
                    files[name] = archive.read(entry)
    except (zipfile.BadZipFile, RuntimeError, EOFError, ValueError, zlib.error) as error:
        fail(f"{path.name}: invalid ZIP: {error}")
    if LOCK not in files or MANIFEST not in files or "tools/project.toml" in files:
        fail(f"{path.name}: expected a setup ZIP with {MANIFEST}, {LOCK} and no project bindings")
    lock(files[LOCK])
    manifest(files[MANIFEST])
    return (files, digest) if with_checksum else files
