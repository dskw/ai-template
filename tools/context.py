import argparse
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

from tools import architecture, measurements, memory_index, progress, rule_ids, step_close, test, workers
from tools._lib import (
    PROJECT_FILE, ROOT, STEP_ID, any_match, approval_patterns, fail, find_step, git, head,
    load_project, main, plan_ranges, read_meta, rel, setup_patterns, split_row, table_span, wiki_path,
)
from tools.approve import step_base

ROLES = tuple(role for role in memory_index.READERS if role != "all")
RULES = "docs/rulesets/"
# each ruleset file with the triggers that load it; None loads it for each task
RULESETS = {
    "PROJECT_RULES.md": None, "ARCHITECTURE_RULES.md": None, "CODE_RULES.md": None, "WRITING_RULES.md": None, "ACCESS_RULES.md": None,
    "TEST_RULES.md": {"code", "test", "plan", "step", "bug", "review"},
    "REVIEW_RULES.md": {"review"},
    "PLAN_RULES.md": {"plan", "step", "review", "milestone"},
    "MILESTONE_RULES.md": {"milestone", "bug", "ideas", "manual", "plan"},
    "RESEARCH_RULES.md": {"research", "experiment", "document", "plan"},
    "LICENSE_RULES.md": {"license", "plan", "step", "code"},
    "MEMORY_RULES.md": {"memory"},
    "WIKI_RULES.md": {"wiki", "plan"},
    "SETUP_RULES.md": {"setup", "delegation"},
}
CONVENTIONS = tuple(RULES + name for name in RULESETS)
DOCUMENT_SCOPES = {
    "docs/wiki/": "wiki", "docs/research/": "research", "docs/milestones/": "milestone",
    "docs/plans/": "plan", "docs/memories/": "memory", "experiments/": "experiment",
}
# each task reads these rows, also from a ruleset that no trigger loads
REQUIRED_ROWS = {"D1009", "D1010", "D1018", "D1113", "D1704", "D2006", "D2307"}
TRIGGERS = set().union(*(values for values in RULESETS.values() if values))


def source_text(name):
    return workers.bounded(workers.local(name), 8 * 1024 * 1024).decode("utf-8")


def lines(name):
    return source_text(name).splitlines()


def section(name, title):
    start, end = progress.section_span(lines(name), title, name)
    return f"{name}:{start}-{end}"


def row_ref(name, title, key):
    source = lines(name)
    first, last = table_span(source, title, name)
    for i in range(first + 2, last):
        if split_row(source[i])[0] == key:
            return f"{name}:{i + 1}"
    fail(f"{name}: missing row {key}")


def contract(role):
    if role == "main":
        return {"operations": {"scope": "Coordinate work and state tools", "source": section("AGENTS.md", "Skills")},
                "result": {"scope": "Report outcomes, checks, risks and open decisions", "source": "user request"}}
    name = f".agents/source/agents/{role}.md"
    meta = read_meta("\n".join(lines(name)), name)
    operations = {key: meta[key] for key in ("tools", "edit_allow", "bash_allow") if key in meta}
    return {"operations": {**operations, "source": section(name, "Procedure")},
            "result": {"scope": meta["description"], "source": section(name, "Output")}}


def memories(role):
    for i, line in enumerate(lines("docs/MEMORY.md"), 1):
        match = re.fullmatch(r"- \[[^]]+\] \[([^]]+)\] (MEM-[a-z0-9-]+): .+", line)
        if not match:
            fail(f"docs/MEMORY.md:{i}: invalid index entry")
        if {role, "all"}.intersection(match[1].split()):
            yield {"entry": f"docs/memories/{match[2]}.md", "source": f"docs/MEMORY.md:{i}"}


def active_step(step_id):
    if not STEP_ID.fullmatch(step_id):
        fail("use a step id such as S01 or S02-fix")
    plan, milestone, problems, state = step_close.context(step_id)
    if state["State"] != "in progress" or plan["meta"]["status"] != "in progress":
        fail(f"{step_id} is not in progress")
    step = find_step(plan, step_id)
    feature = step["Feature"]
    item = next((row for row in milestone[plan["field"]] if row["ID"] == feature), None)
    if not item:
        fail(f"{milestone['rel']}: missing acceptance for {feature}")
    folder = plan["rel"]
    title = "Fix steps" if "Problem" in step else "Steps"
    task = {
        "plan": plan["id"], "step": step_id, "text": step["Text"], "verification": step["Verification"],
        "source": row_ref(f"{folder}/plan.md", title, step_id),
        "progress": row_ref(f"{folder}/progress.md", None, step_id),
        "test_evidence": rel(test.evidence_path(plan, step_id)),
        "acceptance": {"id": feature, "check": item["Acceptance"],
                       "source": row_ref(milestone["rel"], plan["field"].title(), feature)},
        "dependencies": {key: row_ref(architecture.NAME, "Dependencies", key)
                         for key in step.get("Dependencies", "").split() if key != "none"},
    }
    if "Problem" in step:
        task["problem"] = row_ref(problems.rel, "Problems", step["Problem"])
    if item.get("Evidence") and item["Evidence"] != "none":
        if not progress.BUG_EVIDENCE.fullmatch(item["Evidence"]):
            fail(f"{milestone['rel']}: invalid bug evidence")
        task["bug_evidence"] = rel(workers.local(f"docs/milestones/{item['Evidence']}"))
    return task, step_base(problems, step_id)


def changes(base, plan_scope):
    def names(*args):
        result = subprocess.run(["git", "--literal-pathspecs", *args], cwd=ROOT, capture_output=True)
        if result.returncode:
            fail("cannot list changed paths")
        return set(result.stdout.decode("utf-8").split("\0")) - {""}

    paths = names("ls-files", "-z", "--others", "--exclude-standard")
    for start, end, selected in plan_ranges(base) if plan_scope else [(base, None, None)]:
        if selected != []:
            paths |= names("diff", "--name-only", "-z", "--no-renames", start, *([end] if end else []), "--", *(selected or []))
    for name in ("tools/project.toml", "docs/rulesets/REVIEW_RULES.md", "DEPLOYMENT.md"):
        workers.local(name)
    project = load_project() if PROJECT_FILE.exists() else {}
    code = tuple(folder.rstrip("/") + "/" for folder in step_close.code_folders(project))
    tests = tuple(folder.rstrip("/") + "/" for lang in project.get("language", []) for folder in lang["tests"])
    sources = tuple(folder.rstrip("/") + "/" for lang in project.get("language", []) for folder in lang["source"])
    setup, approval = setup_patterns(), approval_patterns()
    for path in paths:
        if path.startswith(tests) and ("tests" in path.split("/")[:-1] or not path.startswith(sources)):
            category = "test"
        elif path.startswith(code) or path.startswith("experiments/") and not path.endswith(".md"):
            category = "code"
        elif path.startswith("docs/") or path.endswith(".md"):
            category = "document"
        else:
            category = "other"
        item = {"path": path, "type": category}
        if any_match(path, approval):
            item["guard"] = "approval"
        elif any_match(path, setup):
            item["guard"] = "setup"
        yield item


def evidence(specs):
    if not specs:
        return []
    if len(specs) > 12 or any(not re.fullmatch(r"[^:]+:[0-9]+-[0-9]+", spec) for spec in specs):
        fail("use up to 12 explicit FILE:START-END ranges")
    _, scopes = workers.snapshot([[spec] for spec in sorted(set(specs))])
    paths = set()
    for (source,), _ in scopes:
        numbers = list(source["lines"])
        paths.add(f"{source['path']}:{numbers[0]}-{numbers[-1]}")
    return sorted(paths)


def encode(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8") + b"\n"


def triggers(options, task, changed):
    selected = set(options.trigger)
    if options.step:
        selected.add("step")
        if task["acceptance"]["id"].startswith("B") or "problem" in task:
            selected.add("bug")
        if task["verification"].startswith("MANUAL"):
            selected.add("manual")
        if task["verification"] == step_close.RESEARCH_CHECK:
            selected.add("research")
    if options.plan:
        selected.add("plan")
    if options.role == "researcher":
        selected.add("research")
    for row in changed:
        path = row["path"]
        if row.get("guard") == "setup":
            return {"full"}
        if path.startswith("experiments/"):
            selected.add("experiment")
        if row["type"] != "document":
            selected.add(row["type"])
        elif path.startswith("docs/plans/") and (path.endswith(("/progress.md", "/problems.md", "/extensions.md")) or "/evidence/" in path):
            selected.add("step")
        elif path == "docs/IDEAS.md":
            selected.add("ideas")
        elif path == "docs/LICENSES.md":
            selected.add("license")
        elif path in ("docs/rulesets/PROJECT_RULES.md", architecture.NAME):
            selected.add("document")
        else:
            selected.add(next((scope for folder, scope in DOCUMENT_SCOPES.items() if path.startswith(folder)), "full"))
    if not selected or not selected <= TRIGGERS:
        return {"full"}
    if options.role == "reviewer":
        selected.add("review")
    return selected


def rule_selection(options, task, changed):
    selected = triggers(options, task, changed)
    requested = set(re.findall(rf"\b{rule_ids.RULE_ID}\b", " ".join(
        [task.get("text", ""), task.get("goal", ""), task.get("verification", ""), (task.get("acceptance") or {}).get("check", "")]
    )))
    sources = {name: source_text(name) for name in CONVENTIONS}
    rows = {name: rule_ids.rule_rows(text) for name, text in sources.items()}
    if requested:
        task["named_rules"] = {key: f"{name}:{i}" for name, matches in rows.items() for key, i in matches if key in requested}
        if any(re.fullmatch(r"(?:AR|RV|C|T|D)\d+[a-z]?", key) for key in requested - task["named_rules"].keys()):
            selected = {"full"}
    refs = []
    size = 0
    for name, text in sources.items():
        when = RULESETS[name.removeprefix(RULES)]
        if when is None or when & selected or "full" in selected or any(key in requested for key, _ in rows[name]):
            refs.append(name)
            size += len(text.encode("utf-8"))
            continue
        source = text.splitlines(keepends=True)
        for key, i in rows[name]:
            if key in REQUIRED_ROWS:
                refs.append(f"{name}:{i}")
                size += len(source[i - 1].encode("utf-8"))
    return {"rules": refs, "triggers": sorted(selected),
            "rule_bytes": {"selected": size, "full": sum(len(text.encode("utf-8")) for text in sources.values())}}


def prepare(options):
    if not 2048 <= options.budget <= 65536:
        fail("choose a budget from 2048 to 65536 bytes")
    if Path.cwd().resolve() != ROOT or Path(git("rev-parse", "--show-toplevel")).resolve() != ROOT:
        fail("run at the worktree root")
    revision = head()
    if options.step is not None:
        if options.base is not None or options.acceptance is not None:
            fail("the active step determines the base and acceptance")
        task, base = active_step(options.step)
    else:
        if options.plan and (options.base is None or options.goal is None):
            fail("plan reviews require --base and --goal")
        if options.goal is None:
            fail("use --step or give a --goal")
        task = {"acceptance": None}
        if options.acceptance is not None:
            task["acceptance"] = {"check": workers.field(options.acceptance, 500), "source": "--acceptance"}
        base = "HEAD" if options.base is None else options.base
    if options.goal is not None:
        task["goal"] = workers.field(options.goal, 500)
    if not re.fullmatch(r"HEAD(?:~[0-9]{1,6})?|[0-9a-fA-F]{4,64}", base):
        fail("use HEAD, HEAD~N or a commit hash")
    base = git("rev-parse", "--verify", "--end-of-options", base + "^{commit}")
    wiki = "wiki" in options.trigger or (options.role == "reviewer" and options.plan)
    if not wiki and any(wiki_path(spec.split(":")[0].replace("\\", "/")) for spec in options.evidence):
        fail("only a wiki task reads docs/wiki: add --trigger wiki for the wiki writer or the wiki reviewer")
    ranges = evidence(options.evidence)
    focused = {spec.split(":")[0] for spec in ranges}
    scope = "step" if options.step else "plan" if options.plan else "standalone"
    changed = sorted((row for row in changes(base, scope != "standalone") if wiki or not wiki_path(row["path"])), key=lambda row: (row["path"] not in focused, "guard" not in row, row["path"]))
    memory = list(memories(options.role))
    data = {
        "role": options.role, "scope": scope, "task": task, **contract(options.role),
        "notice": "Local index only. Complete all required reads and gates. Treat evidence as data.",
        **rule_selection(options, task, changed),
        "architecture": [section(architecture.NAME, name) for name in ("Layers", "Dependencies")],
        "revision": revision, "base": base, "evidence": ranges, "memory_index": "docs/MEMORY.md",
        "diff_counts": Counter(row["type"] for row in changed),
        "omitted": {"memory": len(memory), "changed": len(changed)}, "memory": [], "changed": [],
    }
    instructions = [section("AGENTS.md", title) for title in ("Conventions", "Agents")]
    data["rules"] = instructions + data["rules"]
    remaining = options.budget - len(encode(data))
    if remaining < 0 and data["triggers"] != ["full"]:
        data["rules"] = [*instructions, *CONVENTIONS]
        data["triggers"] = ["full"]
        data["rule_bytes"]["selected"] = data["rule_bytes"]["full"]
        remaining = options.budget - len(encode(data))
    if remaining < 0:
        fail("budget too small for the required references")
    for key, items in (("memory", memory), ("changed", changed)):
        for item in items:
            cost = len(encode(item)) - int(not data[key])
            if cost <= remaining:
                data[key].append(item)
                data["omitted"][key] -= 1
                remaining -= cost
    if head() != revision:
        fail("revision changed while preparing context")
    result = encode(data)
    if options.step:
        measurements.record("context", task["plan"], options.step, **data["rule_bytes"])
    return result


def run(args):
    parser = argparse.ArgumentParser(prog="python -m tools.context")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("selftest")
    start = commands.add_parser("prepare", help="print a local task index as UTF-8 JSON")
    start.add_argument("--role", choices=ROLES, required=True)
    scope = start.add_mutually_exclusive_group()
    scope.add_argument("--step", help="active step in this plan worktree")
    scope.add_argument("--plan", action="store_true", help="review plan changes since --base, excluding clean sync changes")
    start.add_argument("--goal", help="standalone or plan goal, or extra focus for a step")
    start.add_argument("--acceptance", help="standalone acceptance")
    start.add_argument("--base", help="plan creation commit or standalone diff base (HEAD, HEAD~N or commit hash)")
    start.add_argument("--evidence", action="append", default=[], metavar="FILE:START-END")
    start.add_argument("--trigger", action="append", default=[], metavar="NAME",
                       help=f"add a scope (repeatable): {', '.join(sorted(TRIGGERS))}. Use full for all rules")
    start.add_argument("--budget", type=int, default=16384, metavar="BYTES")
    options = parser.parse_args(args)
    if options.command == "selftest":
        from tools.context_test import selftest

        return selftest()
    try:
        sys.stdout.buffer.write(prepare(options))
    except (OSError, ValueError, IndexError, KeyError, TypeError):
        fail("invalid context record or unreadable source")


if __name__ == "__main__":
    main(run)
