import re
import tomllib
from pathlib import Path

MOVED = {}
REMOVED = []

BINDINGS = "tools/project.toml"
RULES = "docs/rulesets/PROJECT_RULES.md"
KEY = re.compile(rb"^wiki\s*=", re.M)
# the wiki of an existing project stays off until its full rewrite
OFF = b'wiki = "off"\n'
SECTION = b"""
## Wiki
The settings of the developer wiki under D2402, D2411 and D2418. `none` means no entry.

| Setting | Value |
|---|---|
| Reader | A junior developer who knows the language but not the project. |
| Extra groups | none |
| Long pages | none |
| Screenshot surfaces | none |
| Capture command | none |
| Page budget | 20 |
"""


def parsed(data):
    try:
        return tomllib.loads(data.decode("utf-8-sig"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError):
        return None


def bound(root):
    """The bindings with the wiki key. None when the project has no bindings or holds the key. False when the edit
    would change another value, so the key needs a hand."""
    path = Path(root) / BINDINGS
    if not path.is_file():
        return None
    data = path.read_bytes()
    old = parsed(data)
    if old is None or "wiki" in old:
        return None
    table = re.search(rb"^\[", data, re.M)
    head = data[:table.start()] if table else data
    end = b"\r\n" if b"\r\n" in data else b"\n"
    if head and not head.endswith(b"\n"):
        head += end
    new = head + OFF.replace(b"\n", end) + (data[table.start():] if table else b"")
    return new if parsed(new) == {**old, "wiki": "off"} else False


def ruled(root):
    """The project rules with the section Wiki, or None when the file is missing or holds the section."""
    path = Path(root) / RULES
    if not path.is_file():
        return None
    data = path.read_bytes()
    if re.search(rb"^## Wiki\s*$", data, re.M):
        return None
    section = SECTION.replace(b"\n", b"\r\n") if b"\r\n" in data else SECTION
    return data.rstrip(b"\r\n") + (b"\r\n" if b"\r\n" in data else b"\n") + section


def check(root):
    found = []
    edit = bound(root)
    if edit is False:
        found.append(f'add the top-level line wiki = "off" to {BINDINGS} by hand, then repeat the update')
    elif edit is not None:
        found.append(f'bind wiki = "off" in {BINDINGS}')
    if ruled(root) is not None:
        found.append(f"add the section Wiki to {RULES}")
    return found


def apply(root):
    for name, data in ((BINDINGS, bound(root)), (RULES, ruled(root))):
        if data:
            (Path(root) / name).write_bytes(data)
