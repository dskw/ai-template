import argparse
import hashlib
import re
from datetime import datetime
from difflib import unified_diff

from tools._lib import (
    DOCS, SENTENCE_END, Fail, commit, extension_rows, fail, git, git_ok, main, milestones, plans, read, read_table, rel,
    require_branch, require_main, require_plan, run as shell, tool_git, words, worktree_path, write, write_table,
)

IDEAS = DOCS / "IDEAS.md"
IDEAS_HEADER = ["ID", "Time", "Source", "Idea"]
IDEA_WORDS = 100
IDEA_ID = re.compile(r"IDEA(\d{3})")
REFERENCE = re.compile(rf"(?<![A-Za-z0-9]){IDEA_ID.pattern}(?![A-Za-z0-9])")
TEMPLATE = """# Ideas

Ideas for features of later milestones that no milestone plans yet. `milestone-propose` reads them.
A milestone that plans an idea removes its row.

| ID | Time | Source | Idea |
|---|---|---|---|
"""


def rows(from_head=False):
    if from_head:
        code, text = shell(["git", "cat-file", "blob", f"HEAD:{rel(IDEAS)}"])
        if code:
            fail("cannot read the committed ideas file")
    else:
        text = read(IDEAS) if IDEAS.exists() else TEMPLATE
    return text, read_table(text, None, IDEAS_HEADER, IDEAS)


def next_id(text):
    # an id is never used twice, so the git history of the file counts too, also from before a move of the file
    history = git("log", "-p", "--all", "--follow", "--", str(IDEAS), check=False)
    numbers = [int(number) for number in IDEA_ID.findall(text + "\n" + history)]
    return f"IDEA{max(numbers, default=0) + 1:03d}"


def check_text(idea):
    if not 1 <= words(idea) <= IDEA_WORDS:
        fail(f"the idea must have 1 to {IDEA_WORDS} words")


def add(idea, source):
    if re.fullmatch(r"E[0-9]+", source):
        extensions = extension_rows(require_plan()["dir"] / "extensions.md")
        matches = [row for row in extensions if row["ID"] == source]
        if len(matches) != 1:
            fail(f"expected one extension {source} in the closing plan")
        source = matches[0]["Source"]
    elif source not in ("user", "agent"):
        fail("the source must be 'user', 'agent' or an extension id")
    check_text(idea)
    text, table = rows()
    row = {
        "ID": next_id(text),
        "Time": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "Source": source,
        "Idea": idea,
    }
    write(IDEAS, write_table(text, None, IDEAS_HEADER, table + [row], IDEAS))
    commit(f"Idea added: {row['ID']}", [IDEAS])
    print(f"added {row['ID']}")


def edit(idea_id, idea):
    """Writes the new text of an idea. The id, the time and the source stay, so each reference to the id holds."""
    check_text(idea)
    text, table = rows()
    found = [row for row in table if row["ID"] == idea_id]
    if not found:
        fail(f"no idea {idea_id}")
    found[0]["Idea"] = idea
    write(IDEAS, write_table(text, None, IDEAS_HEADER, table, IDEAS))
    commit(f"Idea changed: {idea_id}", [IDEAS])
    print(f"changed {idea_id}")


def remove(ids, reason):
    text, table = rows()
    known = {row["ID"] for row in table}
    missing = [item for item in ids if item not in known]
    if missing:
        fail(f"no idea {', '.join(missing)}")
    kept = [row for row in table if row["ID"] not in ids]
    write(IDEAS, write_table(text, None, IDEAS_HEADER, kept, IDEAS))
    commit(f"Ideas removed: {' '.join(ids)} {reason}", [IDEAS])
    print(f"removed {' '.join(ids)}")


def references():
    files = [item["path"] for item in milestones() if not item["archived"] and item["meta"]["status"] != "closed"]
    for plan in plans():
        if not plan["archived"] and plan["meta"]["status"] != "closed":
            for folder in (plan["dir"], worktree_path(plan["id"]) / plan["rel"]):
                files.extend(sorted(folder.glob("*.md")))
    found = {}
    for path in files:
        for match in REFERENCE.finditer(read(path)):
            found.setdefault(match[0], rel(path))
    return found


def consolidate(args):
    parser = argparse.ArgumentParser(prog="python -m tools.ideas consolidate", allow_abbrev=False)
    parser.add_argument("--merge", nargs="+", action="append", default=[], metavar="ID", help="keep the first id of each group")
    parser.add_argument("--order", nargs="+", metavar="ID", help="list every remaining id once")
    parser.add_argument("--apply", metavar="TOKEN", help="apply the preview and commit")
    options = parser.parse_args(args)
    text, table = rows(from_head=options.apply is not None)
    entries = {row["ID"]: row for row in table}
    if len(entries) != len(table) or not all(IDEA_ID.fullmatch(item) for item in entries):
        fail("docs/IDEAS.md needs unique ids of the form IDEA001")
    fixed = references()
    for position, item in enumerate(entries, 1):
        if item in fixed:
            print(f"keep {item} at {position} for {fixed[item]}")
    merged = set()
    for group in options.merge:
        if len(group) < 2:
            fail("a merge needs at least two ids")
        for item in group:
            if item in merged or item not in entries:
                fail(f"unknown or repeated merge id {item}")
            if item in fixed:
                fail(f"cannot merge {item}: {fixed[item]} references it")
            merged.add(item)
        combined = []
        for value in dict.fromkeys(entries[item]["Idea"] for item in group):
            parts = SENTENCE_END.split(value if value.endswith((".", "!", "?")) else value + ".")
            shared = 0
            for old, new in zip(combined, parts):
                if old != new:
                    break
                shared += 1
            combined.extend(parts[shared:])
        idea = " ".join(combined)
        check_text(idea)
        entries[group[0]]["Idea"] = idea
        for item in group[1:]:
            del entries[item]
        print(f"merge {' '.join(group[1:])} into {group[0]}")
    order = options.order or list(entries)
    if len(order) != len(entries) or set(order) != entries.keys():
        fail("--order needs every remaining idea id exactly once")
    for index, row in enumerate(table):
        item = row["ID"]
        if item in fixed and order[index:index + 1] != [item]:
            fail(f"cannot move {item}: {fixed[item]} references it")
    result = write_table(text, None, IDEAS_HEADER, [entries[item] for item in order], IDEAS)
    token = hashlib.sha256((text + "\0" + result).encode("utf-8")).hexdigest()
    if options.apply is None:
        if result == text:
            print("no changes")
            return
        print("order", *order)
        print("".join(unified_diff(text.splitlines(True), result.splitlines(True), "before", "after")), end="")
        print(f"--apply {token}")
        return
    current = read(IDEAS)
    if options.apply != token or current not in (text, result):
        fail("the preview changed, preview again")
    require_branch()
    if not git_ok("diff", "--cached", "--quiet", "--", rel(IDEAS)):
        fail("resolve staged changes to the ideas file first")
    if current != result:
        write(IDEAS, result)
    try:
        tool_git("commit", "--only", "-m", "Ideas consolidated", "--", rel(IDEAS))
    except (Fail, OSError):
        if current != result:
            write(IDEAS, current)
        raise
    print("ideas consolidated")


def run(args):
    require_main()
    if len(args) == 3 and args[0] == "add":
        add(args[1], args[2])
    elif len(args) == 3 and args[0] == "edit":
        edit(args[1], args[2])
    elif len(args) >= 3 and args[0] == "remove":
        remove(args[1:-1], args[-1])
    elif args[:1] == ["consolidate"]:
        consolidate(args[1:])
    else:
        fail('usage: python -m tools.ideas add "<idea>" <user|agent|extension-id> | edit <id> "<idea>" | remove <id> [<id> ...] "<reason>"'
             ' | consolidate [--merge <keep> <id> ...] [--order <id> ...] [--apply <token>]')


if __name__ == "__main__":
    main(run)
