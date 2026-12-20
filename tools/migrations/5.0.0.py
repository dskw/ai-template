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
    "README.md", "DEPLOYMENT.md", "docs/IDEAS.md", "docs/ARCHITECTURE.md", "docs/MEMORY.md", "docs/rulesets/PROJECT_RULES.md",
    "docs/memories/*.md", "docs/design/**/*.md", "docs/wiki/**/*.md", "docs/research/*.md", "docs/milestones/M*.md",
)
# a citation: the link opener, the relative prefix, the folder, the file and the anchor
OLD = re.compile(
    rb"(\]\()?(?<![\w/.-])((?:\.\./)*)(docs/)?(?:(DOCS|CODE|TEST|ARCHITECTURE)_CONVENTIONS|(?<=/)(REVIEW|PROJECT_RULES))\.md(#[\w-]+)?")
# the docs conventions split into several rulesets, so the anchor of a citation selects the file
SECTIONS = {
    "MILESTONE": "lifecycle milestone-file goal features bugs out-of-scope milestone-close versions-and-deployment compatible ideas-file",
    "PLAN": "progressmd plan-file steps fix-steps verification plan-progress-file extensions-file problems-file problems step-execution plan-close tuning gates",
    "ACCESS": "approval-records-and-write-protection commits user-involvement",
    "LICENSE": "licenses-file",
    "RESEARCH": "research-file experiments document-review",
    "ARCHITECTURE": "architecture-file",
    "MEMORY": "local-memory",
    "WIKI": "developer-wiki",
    "SETUP": "agent-tasks skills-agent-definitions-and-agentsmd tools",
}
ANCHORS = {anchor.encode(): name.encode() for name, anchors in SECTIONS.items() for anchor in anchors.split()}


def new_path(match, top):
    """The new text of a citation. `top` is true for a document directly in docs/, whose bare link is relative to docs/."""
    link, up, folder, name, other, anchor = (match[index] or b"" for index in range(1, 7))
    if folder:
        prefix = up + b"docs/rulesets/"
    elif up or (link and top):
        prefix = up + b"rulesets/"
    else:
        prefix = b""
    if name == b"DOCS":
        target = ANCHORS.get(anchor[1:])
        if target is None and not link and not anchor:
            # a citation in a sentence names the folder, because its section can be in each of the files
            return (prefix or b"docs/rulesets/") if folder or up else match[0].replace(b"DOCS_CONVENTIONS.md", b"docs/rulesets/")
        file = (target or b"WRITING") + b"_RULES.md"
    elif name:
        file = name + b"_RULES.md"
    else:
        file = b"REVIEW_RULES.md" if other == b"REVIEW" else b"PROJECT_RULES.md"
    return link + prefix + file + anchor


def rewritten(root, path):
    top = path.parent == Path(root) / "docs"
    return OLD.sub(lambda match: new_path(match, top), path.read_bytes())


def stale(root):
    root = Path(root)
    return sorted({path for pattern in DOCUMENTS for path in root.glob(pattern) if path.is_file() and rewritten(root, path) != path.read_bytes()})


def check(root):
    return [f"rewrite the rule file paths in {path.relative_to(root).as_posix()}" for path in stale(root)]


def apply(root):
    for path in stale(root):
        path.write_bytes(rewritten(root, path))
