import re
from pathlib import Path

import psutil

from tools import rule_ids
from tools._lib import ROOT, fail, git, git_dir, glob_match, read, run as shell, write


PROJECT_RULES = "docs/rulesets/PROJECT_RULES.md"


def shared_rules(ref, sizes):
    # a revision before version 5 holds the rules in the conventions files
    pending = {name for name in sizes if glob_match(name, "docs/*_CONVENTIONS.md") or glob_match(name, "docs/rulesets/*.md")} - {PROJECT_RULES}
    texts = {}
    while pending:
        name = pending.pop()
        if ref:
            code, text = shell(["git", "cat-file", "blob", f"{ref}:{name}"])
            if code:
                fail(text.strip())
        else:
            text = read(ROOT / name)
        texts[name] = text
        for line in text.splitlines():
            if line.startswith("|"):
                continue
            for match in rule_ids.RANGE_SENTENCE.finditer(line):
                target = rule_ids.target_of(name, match[2], sizes, on_disk=False)
                if target and target.startswith(("tools/", ".agents/skills/", ".agents/source/", ".agents/cases/")) and target not in texts:
                    pending.add(target)
    rules, _, errors = rule_ids.definitions(texts)
    if errors:
        fail("\n".join(errors))
    return rules


def summary(ref, sizes, since, before):
    rules = shared_rules(ref, sizes)
    lines = ["Template growth"]
    if since is None:
        lines.append(f"Rules: {len(rules)}")
    else:
        old = shared_rules(since, before)
        added, removed = rules.keys() - old, old.keys() - rules
        edited = {key for key in rules.keys() & old if rules[key] != old[key]}
        lines.append(f"Rules: {len(old)} -> {len(rules)} ({len(rules) - len(old):+d} net, "
                     f"{len(added)} added, {len(edited)} edited, {len(removed)} removed)")
        for label, keys in (("Added", added), ("Edited", edited), ("Removed", removed)):
            ids = sorted(keys, key=lambda key: (rule_ids.id_key(key), key))
            lines.append(f"{label}: {', '.join(ids) or 'none'}")
    for label, pattern in (("Skills", ".agents/skills/*/SKILL.md"), ("Agent definitions", ".agents/source/agents/*.md")):
        count = sum(glob_match(name, pattern) for name in sizes)
        start = f"{sum(glob_match(name, pattern) for name in before)} -> " if since is not None else ""
        lines.append(f"{label}: {start}{count}")
    return lines


def amending():
    process = psutil.Process()
    while process := process.parent():
        if process.name().lower() in ("git", "git.exe"):
            for arg in process.cmdline():
                if arg == "--":
                    break
                if arg == "--amend":
                    return True
            break
    return False


SECTION = re.compile(
    r"(?m)^[ \t]*Template growth\n[ \t]*Rules: \d+ -> \d+ .*\n"
    r"(?:[ \t]*(?:(?:Added|Edited|Removed|Skills|Agent definitions): .*|.*: (?:\d+ bytes.*|gone)|no size change)(?:\n|$))+"
)


def record(args, size_report):
    folder = git_dir().resolve()
    if len(args) != 1 or Path(args[0]).resolve() not in (folder / "COMMIT_EDITMSG", folder / "MERGE_MSG"):
        fail("usage: python -m tools.check --commit-message <Git message file> | selftest")
    path = Path(args[0]).resolve()
    message = SECTION.sub("", read(path)).strip("\n")
    if not re.match(r"#\d+\b", message) and not any(line.strip() and not line.startswith("#") for line in message.splitlines()):
        return
    base = "HEAD^" if amending() else "HEAD"
    parent = git("rev-parse", "--verify", "--quiet", base, check=False)
    report = size_report(git("write-tree"), parent)
    subject, _, body = message.partition("\n\n")
    write(path, "\n\n".join(filter(None, (subject, report, body.lstrip("\n")))) + "\n")
