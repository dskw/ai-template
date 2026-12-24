import re
from pathlib import Path

MOVED = {}
REMOVED = []

RULES = "docs/rulesets/PROJECT_RULES.md"
SECTION = b"""## Work rules
The rules on the work, a procedure or the use of a tool that hold without an end. Propose the text of a row to the user and write it after the approval. The rules of the project start at W100.

| ID | Rule |
|---|---|
"""


def ruled(root):
    """The project rules with the section Work rules before the section Foreign names or at the end, or None when the
    file is missing or holds the section."""
    path = Path(root) / RULES
    if not path.is_file():
        return None
    data = path.read_bytes()
    if re.search(rb"^## Work rules\s*$", data, re.M):
        return None
    end = b"\r\n" if b"\r\n" in data else b"\n"
    section = SECTION.replace(b"\n", end)
    following = re.search(rb"^## Foreign names\s*$", data, re.M)
    if following:
        return data[:following.start()] + section + end + data[following.start():]
    return data.rstrip(b"\r\n") + end + end + section


def check(root):
    return [f"add the section Work rules to {RULES}"] if ruled(root) is not None else []


def apply(root):
    data = ruled(root)
    if data:
        (Path(root) / RULES).write_bytes(data)
