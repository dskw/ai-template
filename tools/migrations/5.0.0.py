import re
from pathlib import Path

MOVED = {
    "docs/DOCS_CONVENTIONS.md": "docs/rulesets/WRITING_RULES.md",
    "docs/CODE_CONVENTIONS.md": "docs/rulesets/CODE_RULES.md",
    "docs/TEST_CONVENTIONS.md": "docs/rulesets/TEST_RULES.md",
    "docs/ARCHITECTURE_CONVENTIONS.md": "docs/rulesets/ARCHITECTURE_RULES.md",
    "docs/PROJECT_RULES.md": "docs/rulesets/PROJECT_RULES.md",
    "docs/REVIEW.md": "docs/rulesets/REVIEW_RULES.md",
}
REMOVED = []

# the project documents that cite a rule file by its path
DOCUMENTS = (
    "README.md", "DEPLOYMENT.md", "docs/IDEAS.md", "docs/ARCHITECTURE.md", "docs/rulesets/PROJECT_RULES.md",
    "docs/memories/*.md", "docs/design/**/*.md", "docs/wiki/**/*.md", "docs/milestones/M*.md",
)
OLD = re.compile(rb"(?:docs/)?(DOCS|CODE|TEST|ARCHITECTURE)_CONVENTIONS\.md|docs/(REVIEW|PROJECT_RULES)\.md")


def new_path(match):
    # the docs conventions split into several rulesets, so a citation names their folder
    if match[1] == b"DOCS":
        return b"docs/rulesets/"
    if match[1]:
        return (b"docs/rulesets/" if match[0].startswith(b"docs/") else b"") + match[1] + b"_RULES.md"
    return b"docs/rulesets/" + (b"REVIEW_RULES.md" if match[2] == b"REVIEW" else b"PROJECT_RULES.md")


def stale(root):
    root = Path(root)
    return sorted({path for pattern in DOCUMENTS for path in root.glob(pattern) if path.is_file() and OLD.search(path.read_bytes())})


def check(root):
    return [f"rewrite the rule file paths in {path.relative_to(root).as_posix()}" for path in stale(root)]


def apply(root):
    for path in stale(root):
        path.write_bytes(OLD.sub(new_path, path.read_bytes()))
