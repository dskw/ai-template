import re

from tools._lib import DOCS, fail, main, read, read_meta, rel, write

INDEX = DOCS / "MEMORY.md"
ENTRIES = DOCS / "memories"
ENTRY_FILE = re.compile(r"^MEM-[a-z0-9]+(?:-[a-z0-9]+)*\.md$")


def load(path):
    name = rel(path)
    text = read(path)
    meta = read_meta(text, name)
    body = text[text.find("\n---\n", 3) + 5 :].strip("\n").split("\n")
    if not body[0].startswith("# ") or not body[0][2:].strip():
        fail(f"{name}: the first line after the frontmatter must be the title '# <summary>'")
    return {"name": path.stem, "rel": name, "meta": meta, "title": body[0][2:].strip(), "body": body[1:]}


def entries():
    return [load(path) for path in sorted(ENTRIES.glob("*.md"))]


READERS = ("main", "implementor", "reviewer", "researcher", "all")


def readers(meta):
    """The readers of an entry: the names of the field `readers`, `main` without it."""
    value = meta.get("readers", "")
    names = value if isinstance(value, list) else re.split(r"[\s,]+", value.strip())
    return [name for name in names if name] or ["main"]


def index_line(entry):
    """The index line of an entry with its type and its readers. A memory with an end of its validity names that end."""
    end = entry["meta"].get("valid-until", "")
    suffix = f" (valid until {end})" if end else ""
    return f"- [{entry['meta'].get('type', '')}] [{' '.join(readers(entry['meta']))}] {entry['name']}: {entry['title']}{suffix}\n"


def index_text():
    return "".join(index_line(entry) for entry in entries())


INJECT_LIMIT = 3


def show_text(index, found):
    """The index for the session start: under the line of each entry with `inject: full` stands its body, indented."""
    bodies = {entry["name"]: entry["body"] for entry in found if entry["meta"].get("inject") == "full"}
    lines = []
    for line in index.splitlines(keepends=True):
        lines.append(line)
        name = line.split("] ", 2)[-1].split(":", 1)[0] if line.startswith("- [") else ""
        lines += [f"  {body}\n" for body in bodies.get(name, []) if body.strip()]
    return "".join(lines)


def selftest():
    index = "- [feedback] [main] MEM-a: A\n- [feedback] [all] MEM-b: B\n"
    found = [
        {"name": "MEM-a", "meta": {"inject": "full"}, "body": ["Body of a.", "", "Second line."]},
        {"name": "MEM-b", "meta": {}, "body": ["Body of b."]},
    ]
    wanted = "- [feedback] [main] MEM-a: A\n  Body of a.\n  Second line.\n- [feedback] [all] MEM-b: B\n"
    if show_text(index, found) != wanted:
        fail(f"memory_index selftest failed: the session start shows {show_text(index, found)!r}, expected {wanted!r}")
    print("memory_index selftest passed: 1 check")


def run(args):
    if args == ["selftest"]:
        selftest()
    elif args == ["show"]:
        print(show_text(read(INDEX), entries()) if INDEX.exists() else "", end="")
    elif not args:
        write(INDEX, index_text())
        print("memory index written")
    else:
        fail("usage: python -m tools.memory_index [show | selftest]")


if __name__ == "__main__":
    main(run)
