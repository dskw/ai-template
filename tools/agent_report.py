"""The report gate of an agent task: the hooks of a provider that refuse a build or test of an agent in the background,
and that hold the stop of an agent while a run of its worktree is active or the worktree holds an uncommitted change.
At a stop that passes, the final text of the agent is its report, and the hook saves it in the folder of the reports."""

import argparse
import datetime
import time
import hashlib
import json
import os
import re
import secrets
import sqlite3
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

from tools._lib import PARK_BRANCH, PROJECT_FILE, ROOT, STEP_EVIDENCE, bound_tiers, model_and_effort, profile_in_use, dirty_files, fail, glob_match, hook_input, load_project, main, main_root, milestone_logs, read, read_meta, run as shell, setup_root, write
from tools.routing import INVOCATION, REPLY_KEYS, ROLES, request_store, unique

USAGE = "usage: python -m tools.agent_report <background | stop> [--provider claude|codex|pi] | retire INVOCATION | finish INVOCATION --provider antigravity --agent AGENT [--status STATUS] | selftest"
REPORTS = "reports"
# the research files that the caller of a researcher commits
RESEARCH = "docs/research/**"


def agents():
    """The names of the agent definitions of the setup."""
    return {path.stem for path in (ROOT / ".agents" / "source" / "agents").glob("*.md")}


def temporary_only(meta):
    """Whether an agent definition lets its agent write only in the temporary folders, which git ignores. Such an
    agent cannot clear an uncommitted change, so the gate skips that check for it."""
    allowed = meta.get("edit_allow")
    if allowed == []:
        return bool(meta.get("tools")) and not {"edit", "write", "bash", "agent"}.intersection(meta["tools"])
    return isinstance(allowed, list) and all(glob.endswith("tmp/**") for glob in allowed)


def temporary_agents():
    """The names of the agent definitions that write only in the temporary folders."""
    folder = ROOT / ".agents" / "source" / "agents"
    return {path.stem for path in folder.glob("*.md") if temporary_only(read_meta(read(path), f".agents/source/agents/{path.name}"))}


def active_runs(root, builds=None):
    """One line per active build or test run of the worktree `root`: a detached run of a tool, the run lock of the test
    tool and a build or bake process in that worktree."""
    from tools import test

    code, output = shell(["git", "rev-parse", "--absolute-git-dir"], cwd=root)
    if code != 0:
        fail(f"{root} is no worktree of the repository: {output.strip()}")
    folder = Path(output.strip())
    lines = []
    for run_folder in sorted(folder.glob("setup-*-run")):
        holder = test.lock_state(run_folder / "run.txt", set())
        if holder and not (run_folder / "exit.txt").exists():
            tool = run_folder.name[len("setup-") : -len("-run")]
            lines.append(f"a run of python -m tools.{tool} is active, {holder}; call python -m tools.{tool} wait")
    holder = test.lock_state(folder / test.RUN_LOCK, set())
    if holder:
        lines.append(f"a test run is active, {holder}")
    place = f" in {Path(root).resolve().as_posix()} ("
    if builds is None:
        builds = test.busy_processes() if PROJECT_FILE.exists() else ()
    for line in builds:
        if place in line:
            lines.append(f"a build is active: {line}")
    return lines


def refusals(root, builds=None, dirty=True):
    """The reasons why an agent of the worktree `root` cannot end its task yet. Without `dirty`, uncommitted changes of
    the worktree do not count."""
    lines = active_runs(root, builds)
    # the step tool commits the evidence of the test runs of a step, the caller of a researcher its research file
    changed = [name for name in dirty_files(cwd=root) if not glob_match(name, STEP_EVIDENCE) and not glob_match(name, RESEARCH)] if dirty else []
    if changed:
        lines.append("the worktree holds uncommitted changes, commit them: " + ", ".join(changed))
    return lines


def report_folder(root):
    """The folder of the saved reports of the worktree `root`: `tmp/reports/` of its plan folder, else of the
    temporary folder of the milestones."""
    _, _, _, folder = run_place(root)
    if folder is not None:
        return folder / "tmp" / REPORTS
    return Path(root) / "docs" / "milestones" / "tmp" / REPORTS


# the tools that build or run tests; `build_tools` adds the build tools of a project, `busy_programs` its programs;
# a name matches in `tools` and in the folder of `project_tools`
BUILD_TOOLS = ("test", "check", "check_package", "release", "perf")


def build_or_test(command, project):
    """Whether a shell command calls a setup tool of BUILD_TOOLS or of `build_tools`, or a program of `busy_programs`.
    An agent runs the tests through the test tool, so the runner of `test_command` needs no own match."""
    tools = [*BUILD_TOOLS, *(re.escape(name) for name in project.get("build_tools", []))]
    packages = ["tools", *([re.escape(project["project_tools"])] if project.get("project_tools") else [])]
    if re.search(r"python3?(?:\.exe)?\s+-m\s+(?:" + "|".join(packages) + r")\.(?:" + "|".join(tools) + r")(?=\s|$|[;&|)])", command):
        return True
    programs = [rule.get("program", "") for rule in project.get("busy_programs", [])]
    return any(re.search(rf"(?:^|[\s;&|(/\\]){re.escape(name)}(?:\.exe)?(?=\s|$|[;&|)])", command) for name in programs if name)


def background_refusal(data, names, project=None):
    """The refusal of a build or test call of a setup agent that runs in the background, or None."""
    agent = data.get("agent_type")
    values = data.get("tool_input") or {}
    if agent not in names or not values.get("run_in_background"):
        return None
    if project is None:
        project = load_project() if PROJECT_FILE.exists() else {}
    if not build_or_test(values.get("command") or values.get("cmd", ""), project):
        return None
    return f"The agent {agent} runs each build and each test in the foreground with the longest timeout of the shell tool. When a tool prints still running, call its wait mode until it prints the result"


def final_text(data):
    """The final text of the agent of a stop: the field of the hook input, else the last text of the agent in its
    transcript."""
    text = data.get("last_assistant_message")
    if isinstance(text, str) and text.strip():
        return text.strip()
    try:
        lines = Path(data.get("agent_transcript_path") or "").read_text(encoding="utf-8", errors="replace").splitlines()
    except (OSError, TypeError):
        return ""
    found = ""
    for line in lines:
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        message = entry.get("message") if isinstance(entry, dict) else None
        if isinstance(entry, dict) and entry.get("type") == "event_msg":
            payload = entry.get("payload")
            if isinstance(payload, dict) and payload.get("type") == "task_complete" and isinstance(payload.get("last_agent_message"), str):
                found = payload["last_agent_message"].strip() or found
        if isinstance(entry, dict) and entry.get("type") == "response_item":
            message = entry.get("payload")
        if not isinstance(message, dict) or message.get("role") != "assistant":
            continue
        content = message.get("content")
        parts = [content] if isinstance(content, str) else [item.get("text", "") for item in content or [] if isinstance(item, dict) and item.get("type") in ("text", "output_text")]
        joined = "\n".join(part for part in parts if part).strip()
        if joined:
            found = joined
    return found


PLACE = re.compile(r"""(?:\bcd|\bgit\s+-C)\s+(?:"([^"]+)"|'([^']+)'|([^\s"'&;|)]+))""")


def agent_root(data, root_of=setup_root):
    """The worktree of an agent: the root that holds most of the paths of its transcript, the paths of its file
    calls and the targets of its `cd` and `git -C`. The field `cwd` of the hook input is the directory of the main
    session, which can stand in the worktree of another plan. It counts only for a transcript without such a path."""
    from tools.pre_write import bound_root

    bound = bound_root(data["agent_id"], create=False) if data.get("agent_id") else None
    if bound and root_of(bound) is not None:
        return root_of(bound)
    roots = Counter()
    try:
        lines = Path(data.get("agent_transcript_path") or "").read_text(encoding="utf-8", errors="replace").splitlines()
    except (OSError, TypeError):
        lines = []
    for line in lines:
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        message = entry.get("message") if isinstance(entry, dict) else None
        content = message.get("content") if isinstance(message, dict) and message.get("role") == "assistant" else None
        calls = [item.get("input") for item in content or [] if isinstance(item, dict) and item.get("type") == "tool_use"] if isinstance(content, list) else []
        payload = entry.get("payload") if isinstance(entry, dict) and entry.get("type") == "response_item" else None
        if isinstance(payload, dict) and payload.get("type") == "function_call":
            try:
                calls.append(json.loads(payload.get("arguments") or "{}"))
            except (json.JSONDecodeError, TypeError):
                pass
        if isinstance(payload, dict) and payload.get("type") == "custom_tool_call" and payload.get("name") == "apply_patch":
            calls.append({"command": payload.get("input")})
        for values in calls:
            if not isinstance(values, dict):
                continue
            paths = [values.get(key) for key in ("file_path", "path", "notebook_path", "workdir", "cwd")]
            command = str(values.get("command") or values.get("cmd") or "")
            paths += ["".join(found) for found in PLACE.findall(command)]
            paths += re.findall(r"^\*\*\* (?:Add File|Update File|Delete File|Move to): (.+)$", command, re.M)
            for path in paths:
                root = root_of(path) if isinstance(path, str) and os.path.isabs(path) else None
                if root is not None:
                    roots[str(root)] += 1
    return Path(roots.most_common(1)[0][0]) if roots else root_of(data.get("cwd") or ".")


def stop_refusal(data, names, builds=None, root_of=setup_root, temporary=None, root=None, invocation=None):
    """The refusal of the stop of a setup agent: its worktree has an active run or an uncommitted change. An
    uncommitted change does not count for an agent of `temporary`, which writes only in the temporary folders. A stop
    that passes saves the final text of the agent as its report. A stop that a stop hook already held once passes, so
    the hook never holds a subagent forever."""
    agent = data.get("agent_type")
    if agent not in names:
        return None
    root = root or agent_root(data, root_of)
    if not data.get("stop_hook_active") and root is not None:
        temporary = temporary_agents() if temporary is None else temporary
        found = refusals(root, builds, dirty=agent not in temporary)
        if found:
            return "The agent task cannot end yet:\n" + "\n".join(f"- {line}" for line in found) + "\nThen end with the report as the final text."
    text = final_text(data)
    if text and root is not None:
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        key = re.sub(r"[^A-Za-z0-9_-]", "", str(data.get("agent_id") or "run"))[:24] or "run"
        if invocation:
            stamp += "-" + invocation
        write(report_folder(root) / f"{stamp}-{agent}-{key}.md", text + "\n")
    return None


RUN_LOG = "agent-runs.jsonl"
# the provider takes the effort of each agent from this variable, before a binding and before an agent start
EFFORT_VARIABLE = "CLAUDE_CODE_EFFORT_LEVEL"


def entries(lines):
    for line in lines:
        try:
            entry = line if isinstance(line, dict) else json.loads(line)
        except (ValueError, RecursionError):
            continue
        if isinstance(entry, dict):
            yield entry


def count(value):
    return value if type(value) is int and 0 <= value < 2**63 else None


def claude_total(row):
    parts = [count(row.get(key)) for key in ("input", "output", "cache_read", "cache_write")]
    return count(sum(parts)) if None not in parts else None


def rate_limits(snapshot, app):
    result = {}
    if not isinstance(snapshot, dict):
        return None
    for key in ("primary", "secondary"):
        window = snapshot.get(key)
        if not isinstance(window, dict):
            continue
        percent = window.get("usedPercent" if app else "used_percent")
        values = {
            "used_percent": percent if type(percent) in (float, int) and 0 <= percent <= 100 else None,
            "window_minutes": count(window.get("windowDurationMins" if app else "window_minutes")),
            "resets_at": count(window.get("resetsAt" if app else "resets_at")),
        }
        if any(value is not None for value in values.values()):
            result[key] = values
    return result or None


def pending_sessions(lines, root, project):
    """Replay one agent transcript. Each result belongs to one call and each wait to one session."""
    calls = {}
    pending = {}
    for entry in entries(lines):
        item = entry.get("payload")
        if entry.get("type") != "response_item" or not isinstance(item, dict):
            continue
        key = item.get("call_id")
        if not isinstance(key, str):
            continue
        if item.get("type") == "function_call":
            try:
                args = json.loads(item.get("arguments") or "{}")
            except (TypeError, ValueError):
                continue
            if not isinstance(args, dict):
                continue
            if item.get("name") == "exec_command":
                command = str(args.get("cmd") or "")
                workdir = Path(str(args.get("workdir") or root))
                if not build_or_test(command, project):
                    continue
                target = re.search(r"""(?:^|\s)--worktree(?:\s+|=)("[^"]+"|'[^']+'|[^\s;&|]+)""", command)
                if target:
                    workdir = (workdir / target[1].strip("\"'")).resolve()
                if workdir == root or setup_root(workdir) == root:
                    calls[key] = key
            elif item.get("name") == "write_stdin":
                session = str(args.get("session_id"))
                if session in pending:
                    calls[key] = pending[session]
        elif item.get("type") == "function_call_output" and key in calls:
            initial = calls.pop(key)
            output = str(item.get("output") or "")
            try:
                result = json.loads(output)
            except ValueError:
                result = None
            if isinstance(result, dict):
                session = result.get("session_id")
                done = result.get("exit_code") is not None or result.get("status") in ("completed", "failed", "cancelled", "canceled")
            else:
                header = output.split("Output:", 1)[0]
                match = re.search(r"(?im)^Process running with session ID (\d+)", header)
                session = match[1] if match else None
                done = re.search(r"(?im)^Process (?:exited with code|cancelled|canceled|failed)", header)
            if done or session is not None:
                pending = {sid: call for sid, call in pending.items() if call != initial}
                if not done:
                    pending[str(session)] = initial
    return pending


def run_usage(lines, provider="claude", thread=None):
    models, efforts, usage = set(), set(), {}
    seconds = before = duration = None
    expected = measured = 0
    pending = False
    limits = limits_source = app_total = None
    threads = set()
    read_entries = 0
    for entry in entries(lines):
        read_entries += 1
        if provider == "codex":
            params = entry.get("params")
            if isinstance(params, dict) and entry.get("method") == "thread/tokenUsage/updated":
                identity = params.get("threadId")
                if isinstance(identity, str) and 0 < len(identity) <= 128:
                    threads.add(identity)
                    tokens = params.get("tokenUsage")
                    if (thread is None or identity == thread) and isinstance(tokens, dict) and isinstance(tokens.get("total"), dict):
                        app_total = tokens["total"]
                continue
            if isinstance(params, dict) and entry.get("method") == "account/rateLimits/updated":
                limits = rate_limits(params.get("rateLimits"), True)
                limits_source = "app_server" if limits else None
                continue
            if thread is not None:
                continue
            message = entry.get("payload")
            if not isinstance(message, dict):
                continue
            if entry.get("type") == "event_msg":
                if message.get("type") == "token_count":
                    info = message.get("info")
                    total = info.get("total_token_usage") if isinstance(info, dict) else None
                    if isinstance(total, dict):
                        usage["total"] = total
                    if isinstance(message.get("rate_limits"), dict):
                        limits = rate_limits(message["rate_limits"], False)
                        limits_source = "transcript" if limits else None
                elif message.get("type") == "task_started":
                    expected += 1
                    pending = True
                elif message.get("type") == "task_complete":
                    expected += int(not pending)
                    pending = False
                    # a run holds one task per turn, and its time is their sum
                    spent = count(message.get("duration_ms"))
                    if spent is not None:
                        measured += 1
                        duration = spent if duration is None else duration + spent
            # the turn context of the rollout file names the model and the effort of the turn
            if entry.get("type") != "turn_context" and (entry.get("type") != "response_item" or message.get("role") != "assistant"):
                continue
        elif provider in ("claude", "pi"):
            try:
                stamp = datetime.datetime.fromisoformat(entry["timestamp"].replace("Z", "+00:00")).timestamp()
            except (KeyError, AttributeError, ValueError, TypeError, OSError, OverflowError):
                stamp = None
            message = entry.get("message")
            own = isinstance(message, dict) and message.get("role") == "assistant"
            expected += int(own)
            if own and stamp is not None and before is not None and stamp >= before:
                measured += 1
                seconds = (seconds or 0) + max(stamp - before, 0)
            before = stamp
            if not own:
                continue
            if isinstance(message.get("usage"), dict):
                spent = message["usage"]
                if provider == "pi":
                    spent = {"input_tokens": spent.get("input"), "output_tokens": spent.get("output"), "total_tokens": spent.get("totalTokens"),
                             "cache_read_input_tokens": spent.get("cacheRead"), "cache_creation_input_tokens": spent.get("cacheWrite")}
                usage[message.get("id") or len(usage)] = spent
        else:
            continue
        for field, values in (("model", models), ("effort", efforts)):
            value = message.get(field)
            if isinstance(value, str) and re.fullmatch(r"[a-zA-Z0-9._:/@+-]{1,128}", value):
                values.add(value)

    source = "transcript" if usage else None
    if thread is None and len(threads) > 1:
        usage.clear()
        models.clear()
        efforts.clear()
        duration = source = None
        measured = expected = 0
    elif app_total is not None:
        source = "app_server"
        usage = {"total": {
            "input_tokens": app_total.get("inputTokens"),
            "cached_input_tokens": app_total.get("cachedInputTokens"),
            "output_tokens": app_total.get("outputTokens"),
            "reasoning_output_tokens": app_total.get("reasoningOutputTokens"),
            "total_tokens": app_total.get("totalTokens"),
        }}

    def total(key):
        counts = [count(item.get(key)) for item in usage.values()]
        return sum(counts) if counts and None not in counts else None

    tokens = total("input_tokens")
    output = total("output_tokens")
    cache = total("cached_input_tokens" if provider == "codex" else "cache_read_input_tokens")
    created = total("cache_creation_input_tokens")
    combined = total("total_tokens")
    if provider == "codex":
        if combined is None and tokens is not None and output is not None:
            combined = tokens + output
        tokens = tokens - cache if tokens is not None and cache is not None and tokens >= cache else None
    result = {
        "model": next(iter(models)) if len(models) == 1 else None,
        "effort": next(iter(efforts)) if len(efforts) == 1 else None,
        "input": tokens,
        "output": output,
        "cache_read": cache,
        "cache_write": created,
        "tokens": combined,
        "reasoning_output": total("reasoning_output_tokens"),
        "usage_source": source,
        "rate_limits": limits,
        "rate_limits_source": limits_source,
        "threads": len(threads) or None,
        "cost_usd": None,
        "quota_units": None,
        "timing_source": "task_complete" if provider == "codex" else "message_timestamp" if provider in ("claude", "pi") else None,
        "timing_interval": "task" if provider == "codex" else "previous_to_assistant" if provider in ("claude", "pi") else None,
        "timing_status": "missing" if not measured else "complete" if measured == expected else "partial",
        "intervals": expected,
        "timed_intervals": measured,
        "seconds": int(seconds) if seconds is not None and measured == expected else None,
        "duration_ms": duration if measured == expected else None,
        "partial_ms": (duration if seconds is None else round(seconds * 1000)) if measured < expected else None,
    }
    if provider == "claude" or (provider == "pi" and combined is None):
        result["tokens"] = claude_total(result)
    if result["tokens"] is None:
        result["usage_gap"] = usage_gap(bool(read_entries), len(threads) > 1 and thread is None)
    return result


# why a run has no tokens; the report names the gap of each group
USAGE_GAPS = ("no transcript", "several threads", "no usage record")


def usage_gap(transcript, threads):
    if not transcript:
        return USAGE_GAPS[0]
    return USAGE_GAPS[1] if threads else USAGE_GAPS[2]


def inferred_tier(provider, agent, model, project=None):
    """The tier of a run without a request, when exactly one tier of the binding names the observed model."""
    if not model:
        return None
    try:
        table = profile_in_use(load_project() if project is None else project, provider)[1]
    except Exception:
        return None
    def names(bound):
        # a Claude binding can hold the alias of a model family, and the transcript holds the full id
        alias = provider == "claude" and bound in ("haiku", "sonnet", "opus")
        return bound == model or bool(alias and re.fullmatch(rf"claude-(?:[0-9]+[.-])*{bound}(?:[.-][0-9]+)*", model))

    tiers = [tier for tier, value in bound_tiers(table, agent).items() if names(model_and_effort(value)[0])]
    return tiers[0] if len(tiers) == 1 else None


def run_effort(tier, project, environment, agent=None):
    """The effort of an agent run and where it comes from. The variable of the provider wins over the binding. An
    effort of the agent start itself is not visible to the hook, so the source says what the record rests on."""
    if environment.get(EFFORT_VARIABLE):
        return environment[EFFORT_VARIABLE], "environment"
    effort = model_and_effort(bound_tiers(profile_in_use(project, "claude")[1], agent).get(tier))[1]
    return (effort, "binding") if effort else ("", "unknown")


def run_place(root):
    """The plan, the step in progress, the label of a parked run and the plan folder of a worktree, from its branch
    and the last start record of its plan."""
    code, name = shell(["git", "-C", str(root), "branch", "--show-current"])
    parts = name.strip().split("/") if code == 0 else []
    if len(parts) == 2 and parts[0] == "plan":
        plan, label = parts[1], ""
    elif len(parts) == 3 and parts[0] == PARK_BRANCH:
        label, plan = parts[1], parts[2]
    else:
        return "", "", "", None
    step, folder = "", None
    for path in (Path(root) / "docs" / "plans").glob(f"{plan}-*/problems.md"):
        folder = path.parent
        for line in read(path).split("\n"):
            if line.startswith("- step started "):
                step = line.split()[3]
    return plan, step, label, folder


MARKER = re.compile(r"^setup-request=([0-9a-f]{32})\r?$", re.M)


def marker(lines, provider):
    matches = set()
    for entry in entries(lines):
        if provider == "codex":
            message = entry.get("payload")
            if entry.get("type") == "event_msg" and isinstance(message, dict) and message.get("type") == "user_message":
                message = {"role": "user", "content": message.get("message")}
            elif entry.get("type") != "response_item":
                continue
        else:
            message = entry.get("message")
        if not isinstance(message, dict) or message.get("role") != "user":
            continue
        content = message.get("content")
        if not isinstance(content, (str, list)):
            continue
        parts = [content] if isinstance(content, str) else [item.get("text") for item in content if isinstance(item, dict) and item.get("type") in ("text", "input_text")]
        for part in parts:
            if isinstance(part, str):
                matches.update(MARKER.findall(part))
    return next(iter(matches)) if len(matches) == 1 else None


def matching_request(database, invocation, provider, agent, tracked=True):
    found = database.execute("SELECT metadata FROM requests WHERE id = ?", (invocation,)).fetchone()
    if not found:
        return None if tracked else {}
    if found[0] is not None:
        selected = json.loads(found[0])
        if isinstance(selected, dict) and (selected.get("provider"), selected.get("agent")) == (provider, agent):
            return selected
    return None


def retire(invocation, root=ROOT, logs=None):
    """Remove a collected standalone result under the same lock as the stop hook."""
    if not INVOCATION.fullmatch(invocation):
        fail("expected a routing invocation id")
    logs = logs or milestone_logs()
    path = logs / RUN_LOG
    if not path.exists():
        return

    def remaining_runs():
        original = read(path)
        kept = []
        for line in original.splitlines(keepends=True):
            try:
                row = json.loads(line)
            except ValueError:
                row = None
            if not isinstance(row, dict) or row.get("invocation") != invocation:
                kept.append(line)
                continue
            if row.get("standalone") != str(root.resolve()):
                fail("retire only standalone runs from their assigned worktree")
        remaining = "".join(kept)
        return remaining if remaining != original else None

    # Keep the worktree evidence until the database cleanup commits.
    with request_store(logs) as database:
        if remaining_runs() is None:
            return
        reports = root / "docs/milestones/tmp/reports"
        if reports.resolve() != root.resolve() / "docs/milestones/tmp/reports":
            fail("refusing linked report folder")
        for report in reports.glob(f"????????-??????-??????-{invocation}-*.md"):
            report.unlink()
        database.execute("DELETE FROM requests WHERE id = ? AND metadata IS NULL", (invocation,))
        if database.execute("SELECT 1 FROM sqlite_master WHERE name='worker_outcomes'").fetchone():
            database.execute("DELETE FROM worker_outcomes WHERE invocation = ?", (invocation,))
    # A stop hook or another retirement may have changed the log between locks.
    with request_store(logs):
        remaining = remaining_runs()
        if remaining is not None:
            write(path, remaining)


def save_run(logs, invocation, provider, agent, status, root, usage, tracked=True):
    plan, step, label, _ = run_place(root) if root is not None else ("", "", "", None)
    with request_store(logs) as database:
        selected = matching_request(database, invocation, provider, agent, tracked)
        if selected is None:
            return False
        started = count(selected.get("requested_ms"))
        stopped = time.time_ns() // 1_000_000
        row = {
            "request_to_record_ms": stopped - started if started is not None and stopped >= started else None,
            "date": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
            "invocation": invocation,
            "provider": provider,
            "agent": agent,
            "plan": plan,
            "step": step,
            "run": label,
            "status": status,
            "profile": selected.get("profile"),
            "binding_profile": selected.get("binding_profile") or None,
            "tier": selected.get("tier") or inferred_tier(provider, agent, usage["model"]),
            "tier_source": "request" if selected.get("tier") else "model" if inferred_tier(provider, agent, usage["model"]) else None,
            "promoted_from": selected.get("promoted_from"),
            "reason": selected.get("reason"),
            "asked_model": selected.get("model") if selected.get("model") != "inherit" else None,
            "asked_effort": selected.get("effort") or None,
            "observed_model": usage["model"] or None,
            "observed_effort": usage["effort"] or None,
            "effort_source": "transcript" if usage["effort"] else "unknown",
            **usage,
        }
        if not plan and root is not None and tracked:
            from tools._lib import open_milestone

            if not open_milestone():
                row["standalone"] = str(root.resolve())
        database.execute("INSERT OR REPLACE INTO requests VALUES (?, NULL)", (invocation,))
        with open(logs / RUN_LOG, "a", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(row) + "\n")
        return True


def finish(invocation, provider, agent, status="completed", logs=None):
    if not isinstance(invocation, str) or not INVOCATION.fullmatch(invocation) or provider != "antigravity" or status not in ("completed", "failed", "incomplete"):
        return False
    try:
        return save_run(logs or milestone_logs(), invocation, provider, agent, status, ROOT, run_usage([], provider))
    except (OSError, sqlite3.Error, ValueError, TypeError, KeyError):
        return False


def report_invocation(text, worker):
    if not worker:
        found = MARKER.findall(text)
        return found[0] if len(found) == 1 else None
    if len(text) > 16384:
        return None
    from tools._lib import Fail

    try:
        reply = json.loads(text, object_pairs_hook=unique)
    except (Fail, ValueError, RecursionError):
        return None
    if not isinstance(reply, dict) or reply.keys() != REPLY_KEYS:
        return None
    value = reply["id"]
    if isinstance(value, str) and INVOCATION.fullmatch(value):
        return value
    return None


def stop_context(data, agent, provider, logs=None):
    from tools.test import worktree_roots

    try:
        lines = read(data.get("agent_transcript_path") or "").splitlines()
    except (OSError, UnicodeError, TypeError):
        lines = []
    invocation = marker(lines, provider) or report_invocation(final_text(data), agent in ROLES.values())
    if invocation:
        try:
            with request_store(logs or milestone_logs()) as database:
                selected = matching_request(database, invocation, provider, agent)
            if selected and isinstance(selected.get("worktree"), str):
                root = Path(selected["worktree"])
                if root in worktree_roots() and (root / ".git").exists():
                    return lines, invocation, root
        except (OSError, sqlite3.Error, ValueError, RecursionError):
            pass
    return lines, invocation, agent_root(data)


def record_run(data, agent, provider="claude", logs=None, context=None):
    try:
        lines, invocation, root = context or stop_context(data, agent, provider, logs)
        tracked = bool(invocation)
        if not tracked:
            key = [provider, agent, data.get("session_id"), data.get("agent_id"), data.get("agent_transcript_path")]
            invocation = hashlib.sha256(json.dumps(key).encode()).hexdigest()[:32] if any(key[3:]) else secrets.token_hex(16)
        status = "stopped" if agent in ROLES.values() else "completed"
        return save_run(logs or milestone_logs(), invocation, provider, agent, status, root, run_usage(lines, provider), tracked=tracked)
    except Exception:
        return False


def hook(refusal, provider="claude"):
    data = hook_input()
    names = agents()
    agent = data.get("agent_type")
    if refusal is stop_refusal and agent in names:
        context = stop_context(data, agent, provider)
        if provider == "codex" and context[2]:
            project = load_project() if PROJECT_FILE.exists() else {}
            pending = pending_sessions(context[0], context[2], project)
            if pending:
                print("Wait for build or test sessions " + ", ".join(pending), file=sys.stderr)
                return 2
        message = refusal(data, names, root=context[2], invocation=context[1])
        if not message:
            record_run(data, agent, provider, context=context)
    else:
        message = refusal(data, names)
    if message:
        print(message, file=sys.stderr)
        return 2
    return 0


def selftest():
    errors, checks = [], 0
    names = {"implementor", "reviewer"}
    project = {"busy_programs": [{"program": "make", "label": "build"}], "test_command": "python -m runner {names}"}

    def call(command, agent="implementor", background=True):
        return {"agent_type": agent, "tool_input": {"command": command, "run_in_background": background}}

    cases = [
        ("a background test run of an agent", call("python -m tools.test sample"), True),
        ("a background check of an agent", call("cd /w && python -m tools.check"), True),
        ("a background build of a bound program", call("make app"), True),
        ("a background build by its path", call("/usr/bin/make app"), True),
        ("a background call of another command", call("python -m tools.timing report"), False),
        ("a background server of an agent", call("python serve.py"), False),
        ("a foreground test run of an agent", call("python -m tools.test sample", background=False), False),
        ("a background test run of the main session", {"tool_input": {"command": "python -m tools.test", "run_in_background": True}}, False),
        ("a background test run of another agent", call("python -m tools.test", agent="other"), False),
    ]
    for title, data, refused in cases:
        checks += 1
        found = background_refusal(data, names, project)
        if (found is not None) != refused:
            errors.append(f"{title}: {found}")
    def event(key, tool=None, **args):
        payload = {"type": "function_call", "name": tool, "arguments": json.dumps(args)} if tool else {"type": "function_call_output", "output": json.dumps(args)}
        return {"type": "response_item", "payload": dict(payload, call_id=key)}

    checks += 1
    command = f'python -m tools.test --review --worktree "{ROOT}" sample'
    review = [event("r", "exec_command", cmd=command, workdir=str(ROOT.parent)), event("r", session_id=4)]
    if pending_sessions(review, ROOT, project) != {"4": "r"} or pending_sessions(review, ROOT.parent, project):
        errors.append("a review must hold the stop in its target worktree")
    timeline = [event("a", "exec_command", cmd="python -m tools.test"), event("a", session_id=3),
                event("b", "write_stdin", session_id=3), event("b", session_id=3)]
    checks += 1
    if pending_sessions(timeline, ROOT, project) != {"3": "a"}:
        errors.append("a second yield must still hold the stop")
    for result in ({"exit_code": 0}, {"exit_code": 1}, {"status": "cancelled"}):
        checks += 1
        end = [event("c", "write_stdin", session_id=3), event("c", **result)]
        if pending_sessions(timeline + end + end, ROOT, project):
            errors.append("a finished session still holds the stop")
    wrapper = call("python -m tools.wrapper build")
    checks += 2
    if background_refusal(wrapper, names, {**project, "build_tools": ["wrapper"]}) is None:
        errors.append("a background call of a build tool of build_tools must refuse")
    if background_refusal(wrapper, names, project) is not None:
        errors.append("a background call of a tool outside build_tools must pass")
    checks += 1
    own = call("python -m own_tools.wrapper build")
    if background_refusal(own, names, {**project, "build_tools": ["wrapper"], "project_tools": "own_tools"}) is None:
        errors.append("a background call of a build tool in the folder of project_tools must refuse")
    checks += 3
    if not temporary_only({"edit_allow": ["docs/plans/*/tmp/**", "docs/milestones/*tmp/**"]}):
        errors.append("an agent that writes only in the temporary folders must skip the dirty check")
    if temporary_only({}) or temporary_only({"edit_allow": ["docs/research/**", "docs/plans/*/tmp/research/**"]}):
        errors.append("an agent that writes outside the temporary folders must keep the dirty check")
    worktree = (main_root() / ".worktrees" / "sample").as_posix()
    command = f"python -m tools.agent_report --worktree {worktree} {worktree}/docs/plans/sample/tmp/report.md --agent reviewer"
    from tools import agent_guard

    if agent_guard.bash_refusal("reviewer", command) is None:
        errors.append("the guard of the reviewer must refuse the report command: the final text of the reviewer is its report")
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder).resolve() / "work"
        root.mkdir()
        for command in (["init", "-q"], ["config", "user.email", "s@example.com"], ["config", "user.name", "s"]):
            subprocess.run(["git", *command], cwd=root, check=True)
        write(root / "a.txt", "a\n")
        write(root / ".gitignore", "docs/milestones/tmp/\n")
        subprocess.run(["git", "add", "a.txt", ".gitignore"], cwd=root, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "a"], cwd=root, check=True)
        build = f"1 build in {root.as_posix()} (make app)"
        checks += 4
        if refusals(root, builds=[]):
            errors.append(f"a clean worktree: {refusals(root, builds=[])}")
        if not any("build is active" in line for line in refusals(root, builds=[build])):
            errors.append("an active build must refuse")
        write(root / "docs" / "research" / "R01.md", "r\n")
        if refusals(root, builds=[]):
            errors.append("a research file that the caller commits must pass")
        (root / "docs" / "research" / "R01.md").unlink()
        write(root / "a.txt", "b\n")
        if not any("uncommitted" in line for line in refusals(root, builds=[])):
            errors.append("a dirty worktree must refuse")
        checks += 2
        if refusals(root, builds=[], dirty=False):
            errors.append("a dirty worktree must pass for an agent that writes only in the temporary folders")
        if not refusals(root, builds=[build], dirty=False):
            errors.append("an active build must refuse also for an agent that writes only in the temporary folders")
        subprocess.run(["git", "checkout", "-q", "--", "a.txt"], cwd=root, check=True)
        git_folder = Path(subprocess.run(["git", "rev-parse", "--absolute-git-dir"], cwd=root, capture_output=True, text=True).stdout.strip())
        other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        try:
            from tools import test

            write(git_folder / "setup-test-run" / "run.txt", f"{test.process_key(other.pid)}\npython -m tools.test\n")
            checks += 2
            if not any("python -m tools.test wait" in line for line in refusals(root, builds=[])):
                errors.append("an active detached run must refuse")
            write(git_folder / "setup-test-run" / "exit.txt", "0\n")
            if refusals(root, builds=[]):
                errors.append(f"an ended detached run must pass: {refusals(root, builds=[])}")
        finally:
            other.kill()
            other.wait()
        transcript = root.parent / "transcript.jsonl"
        reports = root / "docs" / "milestones" / "tmp" / REPORTS
        logs = reports.parent / "logs"
        first_id, second_id = "a" * 32, "b" * 32
        pending = root / "docs/research/tmp/setup-findings/pending.toml"
        write(pending, "draft")
        for key in (first_id, second_id):
            write(reports / f"20260101-120000-000000-{key}-researcher-test.md", key)
        write(logs / RUN_LOG, "".join(json.dumps({"invocation": key, "standalone": str(root.resolve())}) + "\n"
                                      for key in (first_id, second_id)))
        from unittest.mock import patch

        with request_store(logs) as database:
            database.execute("INSERT INTO requests VALUES (?, NULL)", (first_id,))
            database.execute("CREATE TABLE worker_outcomes (invocation TEXT PRIMARY KEY, status TEXT NOT NULL)")
            database.execute("INSERT INTO worker_outcomes VALUES (?, 'completed')", (first_id,))
        replace = os.replace

        def interrupted_replace(source, destination):
            replace(source, destination)
            raise InterruptedError

        with patch.object(os, "replace", interrupted_replace):
            try:
                retire(first_id, root, logs)
            except InterruptedError:
                pass
            else:
                errors.append("retirement did not replace the log")
        retire(first_id, root, logs)
        with request_store(logs) as database:
            checks += 1
            if (database.execute("SELECT id FROM requests WHERE id = ?", (first_id,)).fetchone()
                    or database.execute("SELECT invocation FROM worker_outcomes WHERE invocation = ?", (first_id,)).fetchone()):
                errors.append("interrupted retirement must clear consumed requests and worker outcomes")
        checks += 1
        if (list(reports.glob(f"*-{first_id}-*")) or not list(reports.glob(f"*-{second_id}-*"))
                or json.loads(read(logs / RUN_LOG))["invocation"] != second_id or read(pending) != "draft"):
            errors.append("retiring a collected result twice must preserve other tasks and drafts")
        stop = {"agent_type": "implementor", "agent_id": "a1", "cwd": str(root), "agent_transcript_path": str(transcript)}
        assistant = {"message": {"role": "assistant", "content": [{"type": "text", "text": "step done"}]}}
        write(transcript, json.dumps({"message": {"role": "user", "content": "task"}}) + "\n" + json.dumps(assistant) + "\n")
        checks += 3
        found = stop_refusal(stop, names, builds=[], root_of=lambda path: root)
        saved = sorted(reports.glob("*-implementor-a1.md"))
        if found is not None or len(saved) != 1 or read(saved[0]) != "step done\n":
            errors.append(f"an agent that ends with text only must pass and save the text of its transcript: {found}, {saved}")
        stop_refusal({**stop, "agent_id": "a2", "last_assistant_message": "final words"}, names, builds=[], root_of=lambda path: root)
        saved = sorted(reports.glob("*-implementor-a2.md"))
        if len(saved) != 1 or read(saved[0]) != "final words\n":
            errors.append(f"the stop must save the final message of the hook input: {saved}")
        if stop_refusal({**stop, "agent_type": "other", "agent_id": "a3"}, names, builds=[], root_of=lambda path: root) or list(reports.glob("*-a3.md")):
            errors.append("the stop of another agent must pass without a report")
        write(root / "a.txt", "c\n")
        checks += 3
        found = stop_refusal({**stop, "agent_id": "a4"}, names, builds=[], root_of=lambda path: root, temporary=set())
        if found is None or "uncommitted" not in found or list(reports.glob("*-a4.md")):
            errors.append(f"a stop with an uncommitted change must refuse and save no report: {found}")
        if stop_refusal({**stop, "agent_id": "a5", "stop_hook_active": True}, names, builds=[], root_of=lambda path: root, temporary=set()):
            errors.append("a stop that a hook held once must pass")
        found = stop_refusal({**stop, "agent_type": "reviewer", "agent_id": "a6"}, names, builds=[], root_of=lambda path: root, temporary={"reviewer"})
        if found:
            errors.append(f"the stop of an agent that writes only in the temporary folders must pass a dirty worktree: {found}")
        subprocess.run(["git", "checkout", "-q", "-b", "plan/M001-P001"], cwd=root, check=True)
        plan_folder = root / "docs/plans/M001-P001-sample"
        write(plan_folder / "problems.md", "- step started S01 abc123 2026-01-01\n")
        stop_refusal({**stop, "cwd": str(root.parent), "agent_type": "reviewer", "agent_id": "a7", "last_assistant_message": "plan report"}, names, builds=[], root_of=lambda path: root, temporary={"reviewer"})
        saved = list((plan_folder / "tmp/reports").glob("*-reviewer-a7.md"))
        checks += 1
        if len(saved) != 1 or read(saved[0]) != "plan report\n":
            errors.append("an agent of another worktree saves its report in the selected plan folder")
        subprocess.run(["git", "mv", "a.txt", "moved.txt"], cwd=root, check=True)
        checks += 1
        if not {"a.txt", "moved.txt"} <= set(dirty_files(cwd=root)):
            errors.append("a staged rename exposes both its source and destination to scoped commits")
    turn = {"role": "assistant", "model": "small", "id": "m1", "usage": {"input_tokens": 10, "output_tokens": 4, "cache_read_input_tokens": 7, "cache_creation_input_tokens": 2}}
    lines = [
        json.dumps({"timestamp": "2026-01-01T10:00:00Z", "message": {"role": "user"}}),
        json.dumps({"timestamp": "2026-01-01T10:00:30Z", "message": turn}),
        json.dumps({"timestamp": "2026-01-01T10:01:00Z", "message": turn}),
        json.dumps({"timestamp": "2026-01-01T10:01:10Z", "message": {"role": "user"}}),
        json.dumps({"timestamp": "2026-01-01T10:02:00Z", "message": {**turn, "id": "m2"}}),
        "no json",
    ]
    checks += 4
    found = run_usage(lines)
    if [found[key] for key in ("model", "input", "output", "cache_read", "cache_write", "seconds", "effort", "duration_ms",
                               "tokens", "usage_source")] != ["small", 20, 8, 14, 4, 110, None, None, 46, "transcript"]:
        errors.append(f"a run counts each message once, and its seconds leave the time before a tool result out: {found}")
    bound = {"models": {"claude": {"deep": {"model": "large", "effort": "high"}, "light": "small"}}}
    if run_effort("deep", bound, {}) != ("high", "binding"):
        errors.append("the effort of a run comes from the binding of its tier")
    if run_effort("deep", bound, {EFFORT_VARIABLE: "low"}) != ("low", "environment"):
        errors.append("the variable of the provider wins over the binding")
    if run_effort("light", bound, {}) != ("", "unknown"):
        errors.append("a tier without a bound effort has an unknown effort")
    checks += 2
    with tempfile.TemporaryDirectory() as folder:
        first, second = os.path.join(folder, "first"), os.path.join(folder, "second")
        calls = [
            {"type": "tool_use", "input": {"file_path": os.path.join(second, "a.txt")}},
            {"type": "tool_use", "input": {"command": f'cd "{second}" && run; git -C {second} status; cd {first}'}},
        ]
        script = Path(folder) / "agent.jsonl"
        script.write_text(json.dumps({"message": {"role": "assistant", "content": calls}}) + "\n", encoding="utf-8")
        root_of = lambda path: next((Path(base) for base in (first, second) if str(path).startswith(base)), None)
        found = agent_root({"cwd": first, "agent_transcript_path": str(script)}, root_of)
        if found != Path(second):
            errors.append(f"an agent that works in another worktree than the session has that worktree as its root: {found}")
        if agent_root({"cwd": first, "agent_transcript_path": ""}, root_of) != Path(first):
            errors.append("an agent without a path in its transcript has the directory of the session as its root")
        entries = [
            {"type": "response_item", "payload": {"type": "function_call", "name": "exec_command", "arguments": json.dumps({"cmd": "git status", "workdir": second})}},
            {"type": "response_item", "payload": {"type": "custom_tool_call", "name": "apply_patch", "input": f"*** Begin Patch\n*** Add File: {second}/a.txt\n+a\n*** End Patch"}},
            {"type": "response_item", "payload": {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "Codex report"}]}},
            {"type": "event_msg", "payload": {"type": "task_complete", "last_agent_message": "Codex final report"}},
        ]
        script.write_text("\n".join(json.dumps(entry) for entry in entries), encoding="utf-8")
        data = {"cwd": first, "agent_transcript_path": str(script)}
        checks += 2
        if agent_root(data, root_of) != Path(second):
            errors.append("a Codex tool call selects the worktree in its arguments or patch")
        if final_text(data) != "Codex final report":
            errors.append("a Codex response item supplies the final report")
    from tools.routing import request, route

    with tempfile.TemporaryDirectory() as folder:
        logs = Path(folder)
        write(logs / "asked.json", '{"reviewer":"deep"}')
        project = {"models": {"codex": {"light": "small", "standard": "normal", "deep": "large"}}}
        selected = route("codex", "fast", "reviewer", project=project, environment={})
        job = request(selected, logs)
        other = request({**selected, "model": "other"}, logs)
        script = logs / "transcript"
        data = {"agent_transcript_path": str(script), "cwd": folder, "agent_id": "test"}
        total = {"input_tokens": 15, "cached_input_tokens": 4, "output_tokens": 9}
        event = {"type": "event_msg", "payload": {"type": "token_count", "info": {"total_token_usage": total}}}
        user = {"type": "response_item", "payload": {"role": "user", "content": [{"type": "input_text", "text": "task\n" + job["marker"]}]}}
        assistant = {"type": "response_item", "payload": {"role": "assistant", "model": "actual", "content": other["marker"]}}
        write(script, "\n".join(json.dumps(item) for item in [user, event, event, assistant, {"type": "event_msg", "payload": {"type": "task_complete", "duration_ms": 600}}]))
        checks += 9
        if record_run(data, "researcher", "codex", logs):
            errors.append("a request must match the agent")
        if not record_run(data, "reviewer", "codex", logs) or record_run(data, "reviewer", "codex", logs):
            errors.append("a Codex stop logs once")
        claude = request(route("claude", "fast", "reviewer", project={}, environment={}), logs)
        write(script, json.dumps({"message": {"role": "user", "content": claude["marker"]}}) + "\n" + json.dumps({"message": turn}))
        if not record_run(data, "reviewer", "claude", logs):
            errors.append("a Claude stop logs a separate invocation")
        if not record_run({"cwd": folder, "agent_id": "missing"}, "reviewer", "codex", logs):
            errors.append("an absent transcript still records a stop")
        manual = request(route("antigravity", "balanced", "reviewer", project={}, environment={}), logs)
        if finish(other["invocation"], "antigravity", "reviewer", logs=logs):
            errors.append("a request must match the provider")
        if not finish(manual["invocation"], "antigravity", "reviewer", "failed", logs) or finish(manual["invocation"], "antigravity", "reviewer", logs=logs):
            errors.append("an Antigravity completion logs once")
        rows = [json.loads(line) for line in read(logs / RUN_LOG).splitlines()]
        if len(rows) != 4 or [rows[0][key] for key in ("asked_model", "observed_model", "asked_effort", "observed_effort", "input", "cache_read", "output", "duration_ms")] != ["small", "actual", "low", None, 11, 4, 9, 600]:
            errors.append("Codex keeps requests separate from observations and counts each cumulative total once")
        elif rows[1]["asked_model"] is not None or rows[1]["observed_model"] != "small" or rows[1]["provider"] != "claude":
            errors.append("inheritance does not identify a requested model")
        elif rows[2]["tier"] or rows[2]["input"] is not None or rows[3]["status"] != "failed" or rows[3]["observed_model"]:
            errors.append("missing metrics and old tier files must not supply a measurement")
        done = {"type": "event_msg", "payload": {"type": "task_complete", "duration_ms": 600}}
        rollout = [{"type": "turn_context", "payload": {"model": "actual", "effort": "high"}}, done, done]
        turns = run_usage(rollout, "codex")
        if [turns[key] for key in ("model", "effort", "duration_ms", "usage_gap")] != ["actual", "high", 1200, "no usage record"]:
            errors.append(f"a Codex run takes model and effort from its turn context and sums the time of its tasks: {turns}")
        spent = {"input": 5, "output": 3, "cacheRead": 2, "cacheWrite": 1, "totalTokens": 11}
        session = [{"message": {"role": "assistant", "model": "local", "usage": spent}}, {"message": {"role": "assistant", "model": "local", "usage": spent}}]
        local = run_usage(session, "pi")
        if [local[key] for key in ("model", "input", "output", "cache_read", "tokens")] != ["local", 10, 6, 4, 22] or "usage_gap" in local:
            errors.append(f"a Pi run counts the usage of each assistant message: {local}")
        if run_usage([], "pi").get("usage_gap") != "no transcript" or run_usage([{"message": {"role": "assistant"}}], "pi").get("usage_gap") != "no usage record":
            errors.append("a run without tokens names the gap")
        binding = {"models": {"codex": {"light": "small", "standard": "base", "deep": "base"}}}
        family = {"models": {"claude": {"light": "haiku", "standard": "sonnet", "deep": "opus"}}}
        start = {"timestamp": "2026-01-01T10:00:00Z"}
        reply = {"message": {"role": "assistant"}}
        timed = {**reply, "timestamp": "2026-01-01T10:00:02Z"}
        for events, status, seconds, partial_ms in [([start, timed], "complete", 2, None), ([start, timed, reply], "partial", None, 2000), ([start, reply], "missing", None, None)]:
            timing = run_usage(events, "claude")
            if [timing[k] for k in ("timing_status", "seconds", "partial_ms")] != [status, seconds, partial_ms]:
                errors.append(f"Claude timing coverage: {status}")
        missing = {"type": "event_msg", "payload": {"type": "task_complete"}}
        partial = run_usage([done, missing, done], "codex")
        if [partial[k] for k in ("timing_status", "duration_ms", "partial_ms", "timed_intervals", "intervals")] != ["partial", None, 1200, 2, 3]:
            errors.append("partial task intervals stay separate")
        if run_usage([missing], "codex")["timing_status"] != "missing" or turns["timing_status"] != "complete":
            errors.append("missing and complete timing differ")
        if rows[0]["request_to_record_ms"] is None or rows[0]["cost_usd"] is not None or rows[0]["quota_units"] is not None:
            errors.append("request timing is independent of billing")
        if inferred_tier("claude", "reviewer", "claude-sonnet-5-5", family) != "standard":
            errors.append("a Claude alias names its tier")
        if inferred_tier("codex", "reviewer", "small", binding) != "light" or inferred_tier("codex", "reviewer", "base", binding) or inferred_tier("codex", "reviewer", None, binding):
            errors.append("a run without a request takes its tier from the one tier that binds the observed model")
        if not temporary_only({"tools": ["read", "grep"], "edit_allow": []}) or temporary_only({"tools": ["read", "write"], "edit_allow": []}):
            errors.append("a read-only worker can finish on a dirty worktree, a writer cannot")
        from concurrent.futures import ThreadPoolExecutor

        checks += 1
        completed = [request(selected, logs) for _ in range(8)]
        def stop_job(item):
            script = logs / item["invocation"]
            write(script, json.dumps({"type": "event_msg", "payload": {"type": "user_message", "message": item["marker"]}}))
            return record_run({**data, "agent_transcript_path": str(script)}, "reviewer", "codex", logs)

        with ThreadPoolExecutor(max_workers=4) as pool:
            outcomes = list(pool.map(stop_job, completed))
        ids = [json.loads(line)["invocation"] for line in read(logs / RUN_LOG).splitlines()[4:]]
        if not all(outcomes) or sorted(ids) != sorted(item["invocation"] for item in completed):
            errors.append("concurrent stops retain each invocation")
        checks += 6
        worker = request({**selected, "agent": "setup-explorer"}, logs)
        reply = {"id": worker["invocation"], "status": "blocked", "summary": "no context", "findings": []}
        stopped = {"cwd": folder, "agent_id": "native", "last_assistant_message": json.dumps(reply)}
        if record_run(stopped, "review-worker", "codex", logs) or record_run(stopped, "setup-explorer", "claude", logs):
            errors.append("a final reply must match the provider and role")
        if not record_run(stopped, "setup-explorer", "codex", logs) or record_run(stopped, "setup-explorer", "codex", logs):
            errors.append("a worker id in the final reply matches a request once without a transcript")
        row = json.loads(read(logs / RUN_LOG).splitlines()[-1])
        if row["invocation"] != reply["id"] or row["status"] != "stopped" or row["observed_model"] or row["input"] is not None:
            errors.append("a worker stop without a transcript records no usage or validation")
        if report_invocation(json.dumps({"id": reply["id"]}), True) or report_invocation(worker["marker"], True):
            errors.append("a worker reply must have the complete JSON shape")
        report = {"cwd": folder, "agent_id": "full", "last_assistant_message": "done\n" + other["marker"]}
        if not record_run(report, "reviewer", "codex", logs) or json.loads(read(logs / RUN_LOG).splitlines()[-1])["invocation"] != other["invocation"]:
            errors.append("a full report matches its standalone marker when no transcript exists")
        if report_invocation("prefix " + other["marker"], False) or report_invocation(other["marker"] + "\n" + worker["marker"], False):
            errors.append("an embedded or ambiguous marker cannot identify a request")
        checks += 3
        snapshot = {"primary": {"used_percent": 12.5, "window_minutes": 300, "resets_at": 1234}}
        event["payload"]["rate_limits"] = snapshot
        native = run_usage([event], "codex")
        if native["rate_limits"] != snapshot or native["rate_limits_source"] != "transcript" or native["tokens"] != 24:
            errors.append("a transcript separates the account window from its token counters")
        notification = {"method": "thread/tokenUsage/updated", "params": {"threadId": "thread-private", "tokenUsage": {
            "total": {"inputTokens": 25, "cachedInputTokens": 4, "outputTokens": 10, "reasoningOutputTokens": 3, "totalTokens": 35}}}}
        assistant["payload"]["content"] = "private content"
        write(script, "\n".join(map(json.dumps, [event, notification, notification, assistant])))
        if not record_run({**data, "agent_id": "extra"}, "reviewer", "codex", logs):
            errors.append("a stop accepts Codex notification lines")
        line = read(logs / RUN_LOG).splitlines()[-1]
        row = json.loads(line)
        if ("thread-private" in line or "private content" in line or
                [row[key] for key in ("observed_model", "usage_source", "tokens", "input", "output", "reasoning_output", "cache_read")]
                != ["actual", "app_server", 35, 21, 10, 3, 4]):
            errors.append("a run keeps the latest App Server total without counting the transcript or saving private inputs")
    if errors:
        fail("agent_report selftest failed:\n" + "\n".join(errors))
    print(f"agent_report selftest passed: {checks} checks")
    return 0


def run(args):
    if args == ["selftest"]:
        return selftest()
    if len(args) == 2 and args[0] == "retire":
        retire(args[1])
        return 0
    if args[:1] == ["finish"]:
        parser = argparse.ArgumentParser(prog="python -m tools.agent_report finish")
        parser.add_argument("invocation")
        parser.add_argument("--provider", choices=("antigravity",), required=True)
        parser.add_argument("--agent", required=True)
        parser.add_argument("--status", choices=("completed", "failed", "incomplete"), default="completed")
        if not finish(**vars(parser.parse_args(args[1:]))):
            print("No matching open request or telemetry unavailable", file=sys.stderr)
        return 0
    provider = "claude"
    if args[-2:] in (["--provider", "codex"], ["--provider", "claude"], ["--provider", "pi"]):
        args, provider = args[:-2], args[-1]
    if args == ["background"]:
        return hook(background_refusal, provider)
    if args == ["stop"]:
        return hook(stop_refusal, provider)
    fail(USAGE)


if __name__ == "__main__":
    main(run)
