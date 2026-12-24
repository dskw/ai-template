import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from tools import fixture, milestone_create, plan_create, project
from tools.wiki_check import SAMPLE_RULES
from tools._lib import PROGRESS_HEADER, ROOT, fail, read, table_lines, write, write_bytes

BINDINGS = """product_terms = ["Route"]
start_version = "1.0.0"
main_branch = "main"
ci = "none"
test_suite = "git --version"
test_command = "runner {name}"
test_run_limit = 10
test_support = "src"
[commands]
docs_lint = "git --version"
[security]
manifests = ["src/route.sample"]
[licenses]
commercial = false
paid = false
held = []
free = []
[[language]]
name = "Sample"
source = ["src"]
tests = ["src"]
extensions = [".sample"]
format = ""
lint = ""
"""

SETUP_PAGE = "# Setup\n\n## Stops\nEdit `data/stops.toml` and set `stop_limit`.\n\n## First run\nOpen the map.\n"
WIKI_SAMPLE = {
    "docs/WIKI_PLAN.md": "# Wiki page plan\n\n## Pages\n| Page | Type | Questions |\n|---|---|---|\n| README.md | overview | |\n| start/glossary.md | glossary | |\n| start/setup.md | how-to | Where are the stops? |\n",
    "docs/rulesets/PROJECT_RULES.md": SAMPLE_RULES,
    "docs/wiki/README.md": "# Wiki\n\nSee the [glossary](start/glossary.md) and the [setup](start/setup.md).\n",
    "docs/wiki/start/glossary.md": "# Glossary\n\n| Term | Meaning |\n|---|---|\n| Stop | One halt of a route. |\n",
    "docs/wiki/start/setup.md": SETUP_PAGE,
    "data/stops.toml": 'first = "north"\nsecond = "south"\nthird = "east"\nstop_limit = 3\n',
}

MODES = ("guards", "full", "default", "stale", "revert", "deferred", "plan-mode", "plan-mutation", "set-text", "shared", "extensions", "ideas", "wiki")


def recovery_cases(modes=MODES):
    """The cases of each named mode. A mode builds its own repository."""
    errors, count = [], 0
    for mode in modes:
        found, extra = review_cases(mode)
        errors += found
        count += extra
    return errors, count


def review_cases(mode):
    errors = []
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder) / "main"
        root.mkdir()
        tree = (root / ".worktrees" if mode in ("shared", "ideas") else Path(folder)) / "M001-P001"

        def command(*args, cwd=tree):
            result = subprocess.run(args, cwd=cwd, capture_output=True, encoding="utf-8", errors="replace")
            if result.returncode:
                fail(f"recovery sample {args}: {result.stderr} {result.stdout}")
            return result.stdout.strip()

        def save(title, cwd=tree):
            command("git", "add", ".", cwd=cwd)
            command("git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", "commit", "-qm", title, cwd=cwd)

        def status(*wanted, cwd=tree):
            output = tool("progress", "status", cwd=cwd).strip()
            if any(value not in output for value in wanted):
                errors.append(f"expected {wanted}, got {output}")
            return output

        def tool(name, *args, refused="", cwd=tree, data=None):
            env = dict(SETUP_PROVIDER="codex", SETUP_PROFILE="balanced") if name == "routing" else None
            if data or name == "agent_guard":
                result = subprocess.run([sys.executable, "-B", "-m", "tools." + name, *args], cwd=cwd, env=env and {**os.environ, **env}, input=json.dumps(data) if data else None, capture_output=True, encoding="utf-8", errors="replace")
            else:
                result = fixture.call("tools." + name, *args, cwd=cwd, env=env)
            output = result.stdout + result.stderr
            if (refused and (not result.returncode or refused not in output)) or (not refused and result.returncode):
                fail(f"{name} {args}, expected {refused or 'success'}, got {output}")
            return output

        def verdict(target, number, revision, scope, count="0", refused=""):
            tool("step_close", "complete-review", target, number, revision, scope, count, refused=refused)

        fixture.share()
        write(root / "tools/project.toml", BINDINGS)
        write(root / ".gitignore", "docs/plans/*/tmp/\n__pycache__/\n")
        write(root / "docs/rulesets/REVIEW_RULES.md", read(ROOT / "docs/rulesets/REVIEW_RULES.md"))
        write(root / "docs/rulesets/WRITING_RULES.md", read(ROOT / "docs/rulesets/WRITING_RULES.md"))
        write(root / ".vale.ini", read(ROOT / ".vale.ini"))
        for path in ROOT.glob("tools/vale/styles/Project/*.yml"):
            write(root / path.relative_to(ROOT), read(path))
        for name in ("AGENTS.md", "docs/LICENSES.md", "docs/design/PROJECT.md", ".agents/mcp.yaml"):
            write(root / name, "Route\n")
        write(root / "docs/rulesets/CODE_RULES.md", "## Languages\n" + "\n".join(table_lines(project.LANGUAGE_HEADER, [dict.fromkeys(project.LANGUAGE_HEADER, "Sample")])))
        write(root / "docs/rulesets/TEST_RULES.md", "## Test runner\n| Runner | Support folder |\n|---|---|\n| runner | src |\n")
        milestone = milestone_create.TEMPLATE.format(id="M001", name="route", date="2026-01-01", title="Route")
        write(root / "docs/milestones/M001-route.md", milestone.replace("draft", "open").replace("\n\n## Bugs", "\n| F01 | Route | new | TEST route passes | M001-P001 | in progress |\n\n## Bugs"))
        plan = Path("docs/plans/M001-P001-route")
        text = plan_create.TEMPLATE.format(id="M001-P001", title="Route", milestone="M001", type="feature", field="features")
        write(root / plan / "plan.md", text.replace("draft", "in progress").replace("features: []", "features: [F01]").replace("\n\n## Fix", "\n| S01 | F01 | Route | TEST route passes | | deep | |\n\n## Fix"))
        write(root / plan / "plan.md", read(root / plan / "plan.md") + "- COMMAND docs_lint passes\n")
        plan_create.skeleton(root / plan)
        row = dict(zip(PROGRESS_HEADER, ("S01", "F01", "open", "", "")))
        write(root / plan / "progress.md", "\n".join(table_lines(PROGRESS_HEADER, [row])) + "\n")
        guide = "docs/guide/routes.md"
        if mode == "guards":
            for role in ("reviewer", "implementor"):
                source = f".agents/source/agents/{role}.md"
                write(root / source, read(ROOT / source))
            write(root / ".gitignore", read(ROOT / ".gitignore"))
            write(root / plan / "plan.md", read(root / plan / "plan.md").replace("type: feature", "type: fix").replace("features: [F01]", "bugs: [B01]").replace("S01 | F01", "S01 | B01"))
        elif mode != "full":
            write(root / guide, "# Route\nOpen the map.\n")
            binding = "" if mode == "default" else 'review_mode = "plan"\n' if mode.startswith("plan-") else f'defer_text_reviews = ["{guide}"]\n'
            boundary = '[[security.boundary]]\nname = "guide"\npaths = ["docs/guide/**"]\ninstructions = "Readers follow the guide."\n' if mode == "plan-mode" else ""
            write(root / "tools/project.toml", binding + (BINDINGS.replace("src/route.sample", guide) if mode == "deferred" else BINDINGS) + boundary)
            path = root / plan / "plan.md"
            write(path, read(path).replace("TEST route passes | | deep", "COMMAND docs_lint passes | none | standard"))
            if mode in ("plan-mode", "deferred"):
                write(path, read(path).replace("security:\nsecurity_reason:", "security: skip\nsecurity_reason: The plan changes the guide only."))
        if mode == "wiki":
            for name, sample in WIKI_SAMPLE.items():
                write(root / name, sample)
        command("git", "init", "-qb", "milestone/M001-route", cwd=root)
        for name, value in (("user.name", "t"), ("user.email", "t@t"), ("commit.gpgsign", "false"), ("core.hooksPath", ".no-hooks"), ("core.excludesFile", ".gitignore")):
            command("git", "config", name, value, cwd=root)
        if mode == "shared":
            write(root / "docs/plans/M001-P002-map/plan.md", text.replace("P001", "P002"))
            save("Plan created: M001-P002", root)
        else:
            save("Plan created: M001-P001", root)
        command("git", "worktree", "add", "-qb", "plan/M001-P001", tree, cwd=root)
        if mode == "ideas":
            path = root / "docs/IDEAS.md"
            start = "Save routes. Include the start time. Show it in UTC."
            end = "Save routes. Include the end time. Show it in UTC."
            for entry in ("Draw routes", "Compare routes", start, "Show limits", end):
                tool("ideas", "add", entry, "user" if entry == start else "agent", cwd=root)
            before = read(path)
            revision = command("git", "rev-parse", "HEAD", cwd=root)
            closed = "\nSee IDEA001 and IDEA004.\n"
            write(root / "docs/milestones/archive/M003-route.md", milestone.replace("M001", "M003").replace("draft", "closed") + closed)
            write(root / "docs/plans/archive/M003-P001-route/plan.md", text.replace("M001", "M003").replace("draft", "closed") + closed)
            draft = root / "docs/milestones/M002-route.md"
            write(draft, milestone.replace("M001", "M002") + "\nSee IDEA0040.\n")
            draft_plan = root / "docs/plans/M001-P002-map/plan.md"
            write(draft_plan, text.replace("P001", "P002"))
            extension = tree / plan / "extensions.md"
            write(extension, read(extension) + "| E01 | Export | user | dropped | Deferred to IDEA002 |\n")
            merge = ("--merge", "IDEA003", "IDEA005")
            order = ("--order", "IDEA004", "IDEA002", "IDEA003", "IDEA001")
            preview = tool("ideas", "consolidate", *merge, *order, cwd=root)
            if not all(value in preview for value in ("IDEA002", "IDEA005", "Include the end time.", " ".join(order[1:]), "--apply ")):
                fail(f"incomplete consolidation preview: {preview}")
            apply = ("--apply", preview.split()[-1])

            def unchanged():
                if read(path) != before or command("git", "rev-parse", "HEAD", cwd=root) != revision:
                    fail("a preview or refused consolidation changed the list or committed it")

            unchanged()
            for source in (root / "docs/milestones/M001-route.md", draft, draft_plan, root / plan / "plan.md", tree / plan / "plan.md"):
                original = read(source)
                write(source, original + "\nSee _IDEA001_.\n")
                tool("ideas", "consolidate", *merge, *order, *apply, cwd=root, refused="cannot move IDEA001")
                unchanged()
                write(source, original)
            for args, reason in (
                (("--merge", "IDEA005", "IDEA001"), "cannot move IDEA002"),
                (("--merge", "IDEA002", "IDEA005"), "cannot merge IDEA002"),
                (("--merge", "IDEA003", "IDEA002"), "cannot merge IDEA002"),
                (("--merge", "IDEA003", "IDEA003"), "repeated merge id"),
                ((*merge, *order, "IDEA003"), "exactly once"),
                ((*merge, *apply), "preview changed"),
            ):
                tool("ideas", "consolidate", *args, cwd=root, refused=reason)
                unchanged()
            tool("ideas", "consolidate", *merge, *order, *apply, cwd=root)
            lines = [line for line in before.splitlines() if line.startswith("| IDEA")]
            result = read(path)
            after = [line for line in result.splitlines() if line.startswith("| IDEA")]
            if len(after) != 4 or [after[0], after[1], after[3]] != [lines[3], lines[1], lines[0]]:
                fail("consolidation lost an id, changed an independent row or chose the wrong order")
            parts = ("Save routes", "start time. Show it in UTC.", "end time. Show it in UTC.")
            if not after[2].startswith(lines[2].rsplit(" | ", 1)[0]) or any(after[2].count(part) != 1 for part in parts):
                fail("the merged row lost its identity or a requirement, or kept a duplicate")
            if command("git", "show", "HEAD:docs/IDEAS.md", cwd=root) != result.strip():
                fail("consolidation did not commit the list")
            write(path, before)
            command("git", "commit", "-qm", "Restore original list", "--", "docs/IDEAS.md", cwd=root)
            write(root / "notes.txt", "staged\n")
            command("git", "add", "notes.txt", cwd=root)
            write(root / "notes.txt", "unstaged\n")
            write(path, result)
            original = read(draft)
            write(draft, original + "\nSee __IDEA005__.\n")
            tool("ideas", "consolidate", *merge, *order, *apply, cwd=root, refused="cannot merge IDEA005")
            write(draft, original)
            write(path, result + "Unrelated edit\n")
            tool("ideas", "consolidate", *merge, *order, *apply, cwd=root, refused="preview changed")
            if read(path) != result + "Unrelated edit\n" or command("git", "show", "HEAD:docs/IDEAS.md", cwd=root) != before.strip():
                fail("recovery lost an edit or committed a blocked change")
            write(path, result)
            tool("ideas", "consolidate", *merge, *order, *apply, cwd=root)
            if command("git", "show", "HEAD:docs/IDEAS.md", cwd=root) != result.strip() or read(path) != result:
                fail("recovery did not commit the previewed list")
            if command("git", "diff", "--cached", "--name-only", cwd=root) != "notes.txt" or read(root / "notes.txt") != "unstaged\n":
                fail("recovery changed unrelated files")
            tool("ideas", "add", "Load routes", "user", cwd=root)
            if "| IDEA006 |" not in read(path):
                fail("the next idea reused a merged id")
            return errors, 19
        if mode == "extensions":
            path = tree / plan / "extensions.md"
            header = read(path)
            status("undecided extensions: 0")
            write(path, header + "| E01 | Compare routes | | | |\n")
            tool("progress", "status", refused="Source")
            write(path, header + "| E01 | Compare routes | user | | |\n| E02 | Show limits | agent | | |\n")
            status("undecided extensions: 2")
            save("Record extensions")
            command("git", "merge", "--squash", "plan/M001-P001", cwd=root)
            save("Plan merged: M001-P001", root)
            tool("ideas", "add", "Compare routes", "E01", cwd=root)
            tool("ideas", "add", "Show limits", "E02", cwd=root)
            tool("ideas", "add", "Missing", "E03", cwd=root, refused="expected one extension")
            write(root / plan / "extensions.md", "| ID | Extension | Decision | Detail |\n|---|---|---|---|\n| E03 | Show scale | | |\n")
            tool("ideas", "add", "Show scale", "E03", cwd=root)
            ideas = read(root / "docs/IDEAS.md")
            for entry in ("user | Compare routes", "agent | Show limits", "unknown | Show scale"):
                if f"| {entry} |" not in ideas:
                    errors.append(f"missing idea source for {entry}")
            return errors, 7
        if mode == "shared":
            base = command("git", "rev-parse", "HEAD")
            write(root / "milestone.txt", "change\n")
            save("Plan created: M001-P001", root)
            path = tree / plan / "plan.md"
            write(path, read(path).replace("status: in progress", "status: blocked"))
            save("Edit plan")
            listed = tool("progress", "milestones", cwd=root).split("\n")
            if listed[:5] != ["M001 (open) Route", "- P001 (blocked) Route", "- P002 (draft) Route", "", "Current Milestone: M001 Route"] or not listed[-2].startswith("P001 (F):   0% "):
                errors.append(f"the milestone list must show each plan with the state of its branch, then a blank line and the overview: {listed}")
            tool("plan_close", "park", "M001-P001", "first", cwd=root)
            if command("git", "rev-parse", "HEAD") != base:
                errors.append("parking missed the shared creation commit on the plan branch")
            write(tree / plan / "progress.md", read(tree / plan / "progress.md").replace("open", "complete"))
            write(tree / "src/route.sample", "route\n")
            save("Step closed: M001-P001 S01")
            shallow = root / ".git/shallow"
            write(shallow, command("git", "rev-parse", "HEAD") + "\n")
            tool("plan_close", "reviewed", refused="shallow")
            shallow.unlink()
            output = tool("plan_close", "reviewed")
            if f"start commit: {base[:12]}" not in output or "required verdicts: review security" not in output:
                errors.append(f"shared plan review missed its base or security scope: {output}")
            status(f"start commit: {base[:12]}", "missing review verdict")
            return errors, 5
        if mode == "guards":
            report = "docs/milestones/tmp/report.md"
            reviewer = {"agent_type": "reviewer", "agent_id": "review", "tool_input": {"file_path": report}}
            tool("pre_write", data=reviewer, refused="Shared file")
            other = root / ".worktrees/inspection"
            command("git", "worktree", "add", "-qb", "inspection", other, cwd=root)
            tool("pre_write", cwd=other, data={**reviewer, "agent_type": "implementor"}, refused="Shared file")
            tool("pre_write", cwd=other, data={**reviewer, "agent_id": ""}, refused="Shared file")
            tool("pre_write", cwd=other, data={**reviewer, "tool_input": {"file_path": "docs/milestones/PROGRESS.md"}}, refused="Shared file")
            tool("agent_guard", "edit", cwd=other, data=reviewer)
            tool("pre_write", cwd=other, data=reviewer)
            tool("pre_write", cwd=root, data=reviewer, refused="One agent writes in one worktree")
            job = json.loads(tool("routing", "request", "--provider", "codex", "--agent", "implementor", cwd=other))
            stop = {"agent_type": "implementor", "agent_id": "writer", "cwd": str(root), "last_assistant_message": "done\n" + job["marker"]}
            write(root / "parent.txt", "local\n")
            write(other / "assigned.txt", "unfinished\n")
            output = tool("agent_report", "stop", "--provider", "codex", data=stop, cwd=root, refused="assigned.txt")
            if "parent.txt" in output:
                errors.append("the stop included another worktree")
            (other / "assigned.txt").unlink()
            tool("agent_report", "stop", "--provider", "codex", data=stop, cwd=root)
            if not list((other / "docs/milestones/tmp/reports").glob("*-implementor-writer.md")):
                errors.append("the stop did not save the report in the assigned worktree")
            (root / "parent.txt").unlink()
            write(tree / "route.txt", "plan\n")
            save("Plan change")
            write(root / "route.txt", "milestone\n")
            save("Milestone change", root)
            tool("plan_close", "sync", refused="merge conflict in")
            tool("plan_close", "sync", refused="files with a conflict")
            write(tree / "route.txt", "first\n")
            command("git", "add", "route.txt")
            write(tree / "route.txt", "final\n")
            write(tree / "AGENTS.md", "Updated\n")
            before = command("git", "rev-parse", "HEAD", "MERGE_HEAD", f":{plan.as_posix()}/problems.md")
            output = tool("plan_close", "sync", refused="unstaged")
            if "route.txt" not in output or "AGENTS.md" not in output:
                errors.append(f"missing unstaged paths: {output}")
            if before != command("git", "rev-parse", "HEAD", "MERGE_HEAD", f":{plan.as_posix()}/problems.md") or "withdrawn" in read(tree / plan / "problems.md"):
                errors.append("a blocked sync changed the merge or wrote a withdrawal")
            command("git", "add", "route.txt", "AGENTS.md")
            tool("plan_close", "sync")
            if command("git", "show", "HEAD:route.txt") != "final" or "bug verified withdrawn B01" not in command("git", "show", f"HEAD:{plan.as_posix()}/problems.md"):
                errors.append("the resumed sync missed the final resolution or withdrawal")
            return errors, 14
        if mode == "full":
            status("next step S01", "start S01 before implementation")
        progress = tree / plan / "progress.md"
        problems = tree / plan / "problems.md"
        if mode == "set-text":
            path = tree / plan / "plan.md"
            files = [path, problems, progress, tree / guide]
            for file in files:
                write(file, read(file) + "\n")
            command("git", "add", "--", *files)
            for file in files:
                write(file, read(file) + "\n")
            before = [file.read_bytes() for file in files]
            index = command("git", "ls-files", "--stage")
            revision = command("git", "rev-parse", "HEAD")
            hook = tree / ".no-hooks/pre-commit"
            write(hook, "#!/bin/sh\necho 'refused by hook' >&2\nexit 1\n")
            hook.chmod(0o755)
            valid = "Use the route menu. Check the first waypoint."
            for text, reason in (("word " * 26, "sentence"), ("word " * 20 + "end. " + "word " * 20, "41 words"), (valid, "refused by hook")):
                tool("step_close", "set-text", "S01", text, "--answer", "yes", refused=reason)
                if [file.read_bytes() for file in files] != before or command("git", "ls-files", "--stage") != index or command("git", "rev-parse", "HEAD") != revision:
                    errors.append(f"{reason} changed a file, the index or HEAD")
            hook.unlink()
            write(path, read(path).replace("| Route |", f"| {valid} |"))
            tool("step_close", "set-text", "S01", valid, "--answer", "yes", refused="uncommitted step edit")
            path.write_bytes(before[0])
            tool("step_close", "set-text", "S01", valid, "--answer", "yes")
            changed = command("git", "rev-parse", "HEAD")
            tool("step_close", "set-text", "S01", valid, "--answer", "yes")
            if changed == revision or changed != command("git", "rev-parse", "HEAD") or read(problems).count("- text changed S01 ") != 1:
                errors.append("the step text retry did not produce exactly one commit and one record")
            if f"| {valid} |" not in read(path) or f"old: Route new: {valid}" not in read(problems):
                errors.append("the step text change lost the text or the record")
            staged = command("git", "diff", "--cached", "--name-only").splitlines()
            if [file.read_bytes() for file in files[2:]] != before[2:] or set(staged) != {f"{plan.as_posix()}/progress.md", guide}:
                errors.append("the step text change included unrelated changes")
            return errors, 6
        base = command("git", "rev-parse", "--short=12", "HEAD")
        write(progress, read(progress).replace("open", "in progress"))
        write(problems, read(problems) + f"- step started S01 {base} 2026-01-01\n")
        save("Step started: M001-P001 S01")
        if mode == "wiki":
            page = "docs/wiki/start/setup.md"
            edit = {"tool_input": {"file_path": page}}
            path, name = f"{page}:4: the path data/stops.toml does not exist (D2414)", f"{page}:4: the name stop_limit occurs in no source or test file (D2414)"
            deferred = "warning: 2 stale wiki citations"

            def check(*args):
                result = fixture.call("tools.check", *args, cwd=tree)
                return result.stdout + result.stderr

            def staged():
                return check("--staged")

            if tool("wiki_write", "state").strip() != "closed":
                errors.append("a running step has no wiki window")
            tool("pre_write", data=edit, refused="wiki window")
            tool("wiki_write", "read", data=edit, refused="output for people")
            tool("wiki_write", "read", data={"tool_input": {"path": "docs/wiki"}}, refused="output for people")
            tool("wiki_write", "read", data={"tool_input": {"file_path": "docs/guide/routes.md"}})
            tool("wiki_write", "open", "update", refused="open steps: S01")
            tool("wiki_write", "open", "rewrite", "--answer", "yes", refused="main repository")
            tool("wiki_write", "open", "review", refused="main repository")
            tool("wiki_write", "open", "review", cwd=root, refused="a plan is active")
            tool("wiki_write", "open", "rewrite", "--answer", "yes", cwd=root)
            opened = "wiki window open: rewrite. End it with python -m tools.wiki_write close"
            if opened not in tool("progress", "status", cwd=root):
                errors.append("the status of the main repository hides an open wiki window")
            tool("plan_create", "start", "feature", "map", cwd=root, refused=opened)
            tool("milestone_close", cwd=root, refused=opened)
            tool("wiki_write", "close", cwd=root)
            if "wiki window" in tool("progress", "status", cwd=root):
                errors.append("the status names a closed wiki window")
            tool("wiki_write", "open", "repair", "--answer", "yes", refused="main repository")
            tool("wiki_write", "open", "repair", "--answer", "yes", cwd=root, refused="a plan is active")
            command("git", "mv", "data/stops.toml", "data/halts.toml")
            write(tree / "data/halts.toml", read(tree / "data/halts.toml").replace("stop_limit", "halt_limit"))
            command("git", "add", "data")
            for title, found in (("commit check", staged()), ("full check of the step gate", check())):
                if "ok wiki bundle" not in found or deferred not in found or "(D2414)" in found:
                    errors.append(f"the {title} of an open step must warn for the stale citations of a renamed file and pass the wiki check: {found}")
            save("Rename the stops")
            write(tree / page, SETUP_PAGE + "\nMore.\n")
            command("git", "add", page)
            if "FAIL wiki window" not in staged() or "a commit changes docs/wiki only in a wiki window" not in staged():
                errors.append(f"a commit of a wiki page during a step passed the commit check: {staged()}")
            save("Describe the route")
            tool("step_close", "close", "S01", refused=f"a step never changes docs/wiki ({page})")
            write(progress, read(progress).replace("in progress", "complete"))
            save("Step closed: M001-P001 S01")
            strict = check()
            if "FAIL wiki bundle" not in strict or path not in strict or name not in strict or deferred in strict:
                errors.append(f"the full check of a plan without an open step must refuse the stale citations: {strict}")
            write(tree / "tools/project.toml", 'wiki = "off"\n' + BINDINGS)
            if "ok wiki bundle" not in check():
                errors.append("the full check of a project with the wiki off must skip the stale citations")
            write(tree / "tools/project.toml", BINDINGS)
            opened = tool("wiki_write", "open", "update")
            if "wiki window open: update" not in opened or tool("wiki_write", "state").strip() != "update":
                errors.append("the wiki update of the plan close did not open the window")
            if f"each one: 2\n{path}, now data/halts.toml\n{name}\n" not in opened:
                errors.append(f"the wiki update must list each stale citation by page and line, a renamed file with its new path: {opened}")
            tool("pre_write", data=edit)
            tool("wiki_write", "read", data=edit)
            write(tree / page, SETUP_PAGE.replace("stops.toml", "halts.toml").replace("stop_limit", "halt_limit"))
            command("git", "add", page)
            repaired = staged()
            if "ok wiki bundle" not in repaired or "stale" in repaired:
                errors.append(f"the check must pass after the wiki update repaired the citations: {repaired}")
            if "ok wiki window" not in repaired:
                errors.append(f"a commit of a wiki page inside the wiki update failed the commit check: {repaired}")
            tool("wiki_write", "close", refused="commit the pages before the close")
            save("Wiki update")
            tool("wiki_write", "close")
            tool("pre_write", data=edit, refused="wiki window")
            tool("wiki_write", "read", data=edit, refused="output for people")
            fixes = "| Step | Feature | Problem | Text | Verification |\n|---|---|---|---|---|\n"
            write(tree / plan / "plan.md", read(tree / plan / "plan.md").replace(fixes, fixes + "| S02-fix | F01 | 1 | Repair the page | COMMAND docs_lint passes |\n"))
            write(progress, read(progress) + "| S02-fix | F01 | open | | |\n")
            if "wiki window open: update" not in tool("wiki_write", "open", "update"):
                errors.append("an open fix step of the plan review closed the wiki update")
            tool("wiki_write", "close")
            write(progress, read(progress).replace("complete", "open"))
            write(problems, read(problems) + "- plan stopped F01 reason: later 2026-01-01\n")
            tool("wiki_write", "open", "update")
            tool("wiki_write", "close")
            write(tree / "tools/project.toml", 'wiki = "off"\n' + BINDINGS)
            if "wiki off" not in tool("wiki_write", "open", "update") or tool("wiki_write", "state").strip() != "closed":
                errors.append("a wiki that is off opened a window for the update")
            return errors, 34
        if mode != "full":
            write(tree / guide, "# Routes\nOpen your map.\n")
            if mode in ("plan-mode", "plan-mutation"):
                write(tree / "src/other.sample", "route\n")
            save("Clarify route instructions")
            revision = command("git", "rev-parse", "HEAD")
            if mode == "default":
                tool("step_close", "review", "S01", refused="evidence file")
            tool("test", "COMMAND docs_lint passes", "--step", "S01")
            if mode == "default":
                tool("step_close", "close", "S01", refused="has no review")
            if mode == "plan-mutation":
                evidence = tree / plan / "evidence/S01-test.txt"
                write(evidence, "=== run\nname: route\nexpect: fail\nmutation: route.patch\nexit: 1\noutput:\nfailed\n=== end\n" + read(evidence))
            output = tool("step_close", "review", "S01")
            if mode in ("default", "plan-mutation"):
                if "required verdicts: review\n" not in output:
                    errors.append(f"{mode} needs a full review, got {output}")
                if mode == "plan-mutation" and "review_mode plan: no deferral" not in output:
                    errors.append(f"a kept step review in plan mode does not name its conditions, got {output}")
                tool("step_close", "close", "S01", refused="missing review verdict")
                if mode == "default":
                    if "python -m tools.routing review S01" not in output or "routing request" in output:
                        errors.append(f"the review start does not print the routing command, got {output}")
                    tool("routing", "request", "--agent", "reviewer", "--tier", "deep", refused="tools.routing review S01")
                    tool("routing", "show", "--task", "security", refused="tools.routing review S01")
                    tool("routing", "review", "S01", "--scope", "security", refused="not required")
                    tool("routing", "review", "S01", "--short-check", refused="missing review verdict")
                    tool("routing", "review", "S01", "--promote", "deep", refused="belong together")
                    tool("routing", "review", "S01", "--promote", "standard", "--reason", "Reviewing the lock order again", refused="above standard")
                    routed = json.loads(tool("routing", "review", "S01"))
                    promoted = json.loads(tool("routing", "review", "S01", "--promote", "deep", "--reason", "Reviewing the lock order again"))
                    if (routed["tier"], routed["agent"], "task" in routed) != ("standard", "reviewer", False):
                        errors.append(f"the routed review ignored the recorded tier: {routed}")
                    if (promoted["tier"], promoted["promoted_from"], promoted["reason"]) != ("deep", "standard", "Reviewing the lock order again"):
                        errors.append(f"the promotion lacks its fields: {promoted}")
                    revision = command("git", "rev-parse", "HEAD")
                    tool("step_close", "add-problem", "S01", "1", "Nit", "C001", "timing", guide,
                         "The frame ends one tick late", "Transitions", "Change the scheduler")
                    verdict("S01", "1", revision, "review", "1")
                    tool("routing", "review", "S01", refused="verdict already")
                    tool("step_close", "answer-problem", "N01", "closed immaterial", refused="D902")
                    tool("step_close", "answer-problem", "N01", "closed immaterial Same output and input delivery with no deadline")
                    tool("step_close", "review", "S01", refused="no Important problem")
                    tool("step_close", "answer-problem", "N01", "--replace", "--fixed-by", "HEAD", refused="D904")
                    tool("step_close", "check-problem", "N01", "re-raised The frame ends one tick late", refused="D904")
                    tool("step_close", "check-problem", "N01", "re-raised Accumulated drift loses the next input")
                    status("resolve the re-raised problems")
                    return errors, 11
                return errors, 3
            reported = f"deferred to plan review: S01 {revision} " + ("review_mode plan" if mode.startswith("plan-") else f"isolated plain text replacements in {guide}")
            if reported not in output:
                fail(f"an isolated guide edit did not defer to plan review: {output}")
            status(reported, "step_close close S01")
            if mode == "revert":
                tool("test", "COMMAND docs_lint passes", "--step", "S01")
                tool("step_close", "close", "S01", refused="changed after deferral")
                tool("step_close", "revert", "S01")
                status("step reverted", "finish implementation with step-run")
                tool("step_close", "close", "S01", refused="has no review")
                return errors, 7
            if mode == "stale":
                write(tree / "src/route.sample", "route\n")
                save("Change a dependency")
                status("deferral no longer applies", "step_close review S01 --full")
                tool("step_close", "close", "S01", refused="changed after deferral")
                if "required verdicts: review\n" not in tool("step_close", "review", "S01"):
                    errors.append("a step with a manifest change demanded a security review")
                tool("step_close", "close", "S01", refused="missing review verdict")
                return errors, 8
            before, forced = command("git", "rev-parse", "HEAD"), mode == "deferred"
            tool("step_close", "review", "S01")
            if command("git", "rev-parse", "HEAD") != before:
                errors.append("a repeated deferral changed the revision")
            verdict("S01", "1", revision, "review", refused="no review round")
            if forced:
                recorded = tool("test")
                if "recorded suite passed run suite" not in recorded or command("git", "log", "-1", "--format=%s") != "Test run recorded: M001-P001":
                    errors.append(f"a suite run in the worktree of a plan did not commit its record: {recorded}")
                status(reported, "step_close close S01")
            write(progress, read(progress).replace("in progress", "complete"))
            save("Step closed: M001-P001 S01")
            status(reported, "mandatory plan review")
            unheld = "security: skip does not hold, the plan touched dependency list"
            tool("plan_close", "merge", "M001-P001", refused=unheld if forced else "run review-plan", cwd=root)
            output = tool("plan_close", "reviewed")
            if reported not in output:
                errors.append("plan review did not identify deferred work")
            if ("required verdicts: review security\n" if forced else "required verdicts: review\n") not in output:
                errors.append(f"{mode}: wrong scopes of the plan review, got {output}")
            if mode == "plan-mode" and f"security: skip. The plan merge records for the milestone review: {guide}" not in output:
                errors.append(f"a skipped plan did not name its touched boundary path, got {output}")
            if forced and unheld not in output:
                errors.append(f"a skipped plan with a manifest change got no security review, got {output}")
            status(reported, "tier: deep", "missing review verdict")
            revision = command("git", "rev-parse", "HEAD")
            tool("plan_close", "review-passed", refused="missing review verdict")
            verdict("plan", "1", revision, "review")
            if forced:
                tool("plan_close", "review-passed", refused=f"{revision}: security")
                tool("test")
                verdict("plan", "1", revision, "security")
                tool("test")
            tool("plan_close", "review-passed")
            status("plan review pass recorded")
            if forced:
                code = "from tools import plan_close, _lib; plan_close.record_merge_runs(_lib.active_plans()[0], [('SUITE', '', 'passed 1')])"
                merged = subprocess.run([sys.executable, "-B", "-c", code], cwd=root, capture_output=True, encoding="utf-8", errors="replace")
                records = read(root / plan / "problems.md")
                if merged.returncode or "suite passed merge suite" not in records or command("git", "log", "-1", "--format=%s", cwd=root) != "Test run recorded: M001-P001":
                    errors.append(f"the merge did not record and commit its passed run: {merged.stdout}{merged.stderr}")
            return errors, 15
        write(tree / "src/route.sample", "route\n")
        status("step S01: in progress", "uncommitted changes", "outside plan records: none")
        save("Add route")
        status("evidence missing", "resume verification")
        evidence = tree / plan / "evidence/S01-test.txt"
        write(evidence, "=== run\nname: route\nexit: 1\noutput:\nfailed\n=== end\n")
        status("failed verification and fix its cause")
        write(evidence, read(evidence) + "=== run\nname: route\nexit: 0\noutput:\nok\n=== end\n")
        status("evidence uncommitted", "before review-step")
        write(problems, read(problems) + "- step reviewed S01 2026-01-01\n")
        save("Step reviewed: M001-P001 S01")
        before = command("git", "rev-parse", "HEAD")
        status("step review round 1 started", "restart round 1")
        if command("git", "rev-parse", "HEAD") != before or command("git", "status", "--porcelain") or (tree / plan / "tmp").exists():
            errors.append("status changed Git, the worktree or the temporary folder")
        tool("step_close", "close", "S01", refused="restart S01 review")
        tool("step_close", "review", "S01")
        revision = command("git", "rev-parse", "HEAD")
        status("step review round 1 started", "tier: deep", f"start commit: {base}", f"{revision} review <count>")
        if "security" in status():
            errors.append("a step with a manifest change demanded a security review")
        tool("routing", "review", "S01", "--scope", "security", refused="not required")
        tool("step_close", "close", "S01", refused="missing review verdict")
        tool("step_close", "review", "S01", refused="missing review verdict")
        verdict("S01", "2", revision, "review", refused="wrong round")
        verdict("S01", "1", before, "review", refused="wrong round")
        verdict("S01", "1", revision, "review", "1", refused="expected 0 problems")
        report = tree / plan / "tmp/report.txt"
        write(report, "1 problem\nSeverity: Important\nRule: C001\nTopic: routes\nLocation: src\nTrigger: no route\nClass: routes\nFix: add route\nCause: missing input\nEvidence: No route on start\n")
        tool("step_close", "import-problems", "S01", "2", str(report), refused="no pending verdict")
        tool("step_close", "import-problems", "S01", "1", str(report))
        tool("step_close", "import-problems", "S01", "1", str(report))
        if read(tree / plan / "evidence/N01.txt") != "No route on start\n":
            errors.append("missing evidence of the imported problem")
        status("unanswered problems: N01", "imported without verdict: N01", f"{revision} review <count>")
        verdict("S01", "1", revision, "review", refused="expected 1 problems")
        verdict("S01", "1", revision, "review", "1")
        completed = command("git", "rev-parse", "HEAD")
        verdict("S01", "1", revision, "review", "1")
        if command("git", "rev-parse", "HEAD") != completed:
            errors.append("a verdict retry changed the review")
        verdict("S01", "1", revision, "review", refused="different review verdict")
        status("step review round 1 completed", "answer the open problems")
        write(tree / "src/route.sample", "route fix\n")
        save("Fix route")
        tool("step_close", "answer-problem", "N01", "--fixed-by", "HEAD")
        status("step review round 1 completed", "check the fixes in the next round")
        tool("step_close", "review", "S01")
        revision = command("git", "rev-parse", "HEAD")
        status("step review round 2 started", f"{revision} review <count>")
        verdict("S01", "2", revision, "security", refused="wrong round")
        verdict("S01", "2", revision, "review")
        status("step review round 2 completed", "record the checks for N01 in round 2")
        tool("step_close", "check-problem", "N01", "confirmed")
        write(tree / "src/route.sample", "changed\n")
        save("Further change")
        tool("step_close", "close", "S01", refused="changed after review")
        tool("step_close", "answer-problem", "N01", "--replace", "--fixed-by", "HEAD")
        tool("step_close", "close", "S01", refused="the answer has no check")
        tool("step_close", "check-problem", "N01", "confirmed")
        write(tree / plan / "plan.md", read(tree / plan / "plan.md").replace("TEST route passes", "MANUAL route"))
        save("Use the manual route check")
        tool("step_close", "review", "S01")
        status("step review round 2 started", "missing review verdict")
        revision = command("git", "rev-parse", "HEAD")
        verdict("S01", "2", revision, "review")
        tool("step_close", "close", "S01", refused="[check_package]")
        write(problems, read(problems) + f"- plan manual passed route {command('git', 'rev-parse', '--short=12', 'HEAD')} 2026-01-01\n")
        save("Record the previous manual pass")
        tool("step_close", "close", "S01", refused="python -m tools.check fails")
        manual = command("git", "rev-parse", "HEAD")
        if "- manual passed S01 route " not in command("git", "show", f"HEAD:{plan.as_posix()}/problems.md") or "command: MANUAL" not in read(evidence):
            errors.append("the manual pass did not survive the failed step gate")
        tool("step_close", "close", "S01", refused="python -m tools.check fails")
        if command("git", "rev-parse", "HEAD") != manual or read(evidence).count("command: MANUAL") != 1:
            errors.append("a step gate retry duplicated the manual pass")
        write(progress, read(progress).replace("in progress", "complete"))
        status("uncommitted step S01: complete", "uncommitted step transition")
        save("Step closed: M001-P001 S01")
        tool("step_close", "import-problems", "plan", "1", str(report), refused="no review round")
        tool("plan_close", "merge", "M001-P001", refused="no security review: the plan touched dependency list", cwd=root)
        tool("plan_close", "reviewed")
        revision = command("git", "rev-parse", "HEAD")
        status("no open step, run plan-close", "plan review round 1 started", "missing review verdict", "failed test names",
               "without opening another round", "python -m tools.test\n", 'python -m tools.test "COMMAND docs_lint passes"')
        tool("step_close", "import-problems", "plan", "2", str(report), refused="no pending verdict")
        tool("plan_close", "review-passed", refused="missing review verdict")
        verdict("plan", "1", revision, "security")
        tool("plan_close", "review-passed", refused=f"{revision}: review")
        write(tree / "src/route.sample", "late change\n")
        verdict("plan", "1", revision, "review", refused="revision changed")
        save("Late plan change")
        verdict("plan", "1", revision, "review", refused="revision changed")
        tool("plan_close", "reviewed")
        revision = command("git", "rev-parse", "HEAD")
        verdict("plan", "1", revision, "review")
        tool("plan_close", "review-passed", refused=f"{revision}: security")
        verdict("plan", "1", revision, "security")
        status("plan review round 1 completed", "continue review-plan")
        write(tree / "src/route.sample", "new plan input\n")
        save("Changed after plan verdict")
        tool("plan_close", "review-passed", refused="changed after review")
        tool("plan_close", "reviewed")
        revision = command("git", "rev-parse", "HEAD")
        tool("step_close", "import-problems", "plan", "1", str(report))
        verdict("plan", "1", revision, "review", "1")
        verdict("plan", "1", revision, "security")
        for number in ("2", "3"):
            write(tree / "src/route.sample", f"plan fix {number}\n")
            save("Fix plan")
            options = ["--replace"] if number == "3" else []
            tool("step_close", "answer-problem", "N02", "--fixed-by", "HEAD", *options)
            tool("plan_close", "reviewed")
            revision = command("git", "rev-parse", "HEAD")
            status(f"plan review round {number} started", f"{revision} review <count>")
            tool("plan_close", "review-passed", refused="missing review verdict")
            verdict("plan", number, revision, "review")
            if number == "2":
                status("plan review round 2 completed", "record the checks for N02 in round 2")
            tool("step_close", "check-problem", "N02", "re-raised still missing" if number == "2" else "confirmed")
        tool("plan_close", "review-passed")
        tool("plan_close", "review-passed")
        status("plan review pass recorded")
        command("git", "-c", "user.name=t", "-c", "user.email=t@t", "merge", "--squash", "plan/M001-P001", cwd=root)
        if "uncommitted changes in the main repository" not in status(cwd=root):
            errors.append("missing warning for a staged squash without PLAN_MERGE")
        write(root / ".git/PLAN_MERGE", "M001-P001\n")
        if "interrupted plan merge" not in status(cwd=root):
            errors.append("missing interrupted plan merge")
    return errors, 58
