import re
import subprocess
import tomllib
from pathlib import Path, PurePosixPath

MOVED = {}
REMOVED = []

PLAN = "docs/WIKI_PLAN.md"
OLD_HEADER = re.compile(rb"^\| Page \| Kind \| Questions \|", re.M)
NEW_HEADER = b"| Page | Type | Questions |"
BASELINE = "docs/RENAMES.md"
BINDINGS = "tools/project.toml"
HEAD = """# Open renames

The names that still hold the word of C010 in `docs/rulesets/CODE_RULES.md`. The name check reports them as warnings until their rename.
Print each line with `python -m tools.check_names list`.

## Hits
| Path | Name | Count | Owner | Proposal |
|---|---|---|---|---|
"""
WORDS = {"kind": "type", "kinds": "types"}
TOKEN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
PART = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+")
PROSE = (".md", ".txt")
DATA = (".csv", ".ini", ".json", ".jsonc", ".ron", ".toml", ".xml", ".yaml", ".yml")
# the release replaces the setup files, the provider outputs and the vendored code; only a tool writes a record
SKIPPED = (
    ".agents/", ".claude/", ".codex/", ".pi/", ".git/", "tools/", "vendor/", "docs/rulesets/", "docs/milestones/", "docs/plans/",
    "docs/reviews/", "docs/wiki/assets/", "AGENTS.md", "CLAUDE.md", ".mcp.json", ".vale.ini", BASELINE,
)
KEPT = (BINDINGS, "docs/rulesets/PROJECT_RULES.md", ".agents/mcp.yaml")


def cased(part):
    new = WORDS[part.lower()]
    return new.upper() if part.isupper() else new.capitalize() if part[0].isupper() else new


def proposal(token, name):
    new = PART.sub(lambda match: cased(match[0]) if match[0].lower() in WORDS else match[0], token)
    file = PurePosixPath(name)
    if new.strip("_").lower() not in WORDS.values() or file.suffix in PROSE:
        return new
    new = new.strip("_")
    stem = re.sub(r"[^A-Za-z0-9]+", "_", file.stem).strip("_").removesuffix("_test") or "item"
    if new.isupper():
        return f"{stem.upper()}_{new}"
    if new[0].isupper():
        return "".join(part.capitalize() for part in stem.split("_")) + new
    return f"{stem.lower()}_{new}"


def files(root):
    result = subprocess.run(["git", "ls-files", "-co", "--exclude-standard", "-z"], cwd=root, capture_output=True)
    if result.returncode == 0:
        names = [name for name in result.stdout.decode("utf-8", "replace").split("\0") if name]
    else:
        names = [path.relative_to(root).as_posix() for path in Path(root).rglob("*")]
    return sorted(name for name in names if name in KEPT or not name.startswith(SKIPPED))


def roots(root, key):
    try:
        entries = tomllib.loads((Path(root) / BINDINGS).read_text(encoding="utf-8-sig")).get("language", [])
        return tuple(folder.rstrip("/") + "/" for entry in entries for folder in entry.get(key, []))
    except (OSError, ValueError, AttributeError, TypeError):
        return ()


def owner(name, tests, source):
    if tests and name.startswith(tests):
        return "project tests"
    if source and name.startswith(source):
        return "project code"
    suffix = PurePosixPath(name).suffix
    if suffix in PROSE or name.startswith("docs/"):
        return "project documents"
    return "project data" if suffix in DATA else "project code"


def rows(root):
    """One row per file and name that holds the word, with the count of its hits."""
    tests, source = roots(root, "tests"), roots(root, "source")
    found = []
    for name in files(root):
        path = Path(root) / name
        if not path.is_file() or path.is_symlink():
            continue
        data = path.read_bytes()
        if 0 in data[:8192]:
            continue
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            continue
        counts = {}
        for token in TOKEN.findall(text):
            if any(part.lower() in WORDS for part in PART.findall(token)):
                counts[token] = counts.get(token, 0) + 1
        for token, count in sorted(counts.items()):
            cells = (name.replace("|", "\\|"), f"`{token}`", str(count), owner(name, tests, source), f"`{proposal(token, name)}`")
            found.append("| " + " | ".join(cells) + " |\n")
    return found


def planned(root):
    path = Path(root) / PLAN
    return path.is_file() and OLD_HEADER.search(path.read_bytes())


def check(root):
    found = []
    if planned(root):
        found.append(f"rename the column of the page types in {PLAN}")
    if not (Path(root) / BASELINE).is_file():
        found.append(f"list the names with the word of C010 in {BASELINE}: {len(rows(root))} rows")
    return found


def apply(root):
    if planned(root):
        path = Path(root) / PLAN
        path.write_bytes(OLD_HEADER.sub(NEW_HEADER, path.read_bytes(), count=1))
    path = Path(root) / BASELINE
    if not path.is_file():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes((HEAD + "".join(rows(root))).encode("utf-8"))
