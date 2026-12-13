"""Logs the duration of each tool call of an agent session and reports the slowest calls and the time per tool.

Hook entries: `start` runs before a tool call, `end` after it. The log of a session lies in the log folder of the
milestones of the main repository, one line per call. `report [<log>]` prints the slowest calls and the time per tool of the newest log."""

import json
import sqlite3
import subprocess
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from pathlib import Path

from tools._lib import ROOT, fail, hook_input, main, milestone_logs
from tools.workers import ROLES

LOG_DIR = milestone_logs()
SLOWEST = 15


def session_of(data):
    return str(data.get("session_id") or "session").replace("/", "_")


def call_id(data):
    return str(data.get("tool_use_id") or data.get("call_id") or data.get("tool_name") or "call")


def detail(data):
    values = data.get("tool_input") or data.get("args") or {}
    for key in ("command", "file_path", "filePath", "path", "description", "pattern"):
        if isinstance(values.get(key), str):
            return values[key][:120].replace("\n", " ")
    return ""


def pending_path(session):
    return LOG_DIR / f"{session}.pending.sqlite3"


def log_path(session):
    return LOG_DIR / f"{session}.jsonl"


@contextmanager
def pending_store(session):
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(pending_path(session))) as database:
        with database:
            database.execute("BEGIN IMMEDIATE")
            database.execute("CREATE TABLE IF NOT EXISTS pending (call_id TEXT PRIMARY KEY, started REAL NOT NULL)")
            yield database


def start():
    data = hook_input()
    if data.get("agent_type") in ROLES.values():
        print("Excerpt workers use only the supplied input. Tool calls are disabled.", file=sys.stderr)
        return 2
    with pending_store(session_of(data)) as database:
        database.execute("INSERT OR REPLACE INTO pending VALUES (?, ?)", (call_id(data), time.time()))


def end():
    data = hook_input()
    session = session_of(data)
    with pending_store(session) as database:
        row = database.execute("SELECT started FROM pending WHERE call_id = ?", (call_id(data),)).fetchone()
        if row is None:
            return
        database.execute("DELETE FROM pending WHERE call_id = ?", (call_id(data),))
        started = row[0]
        entry = {
            "at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(started)),
            "tool": str(data.get("tool_name") or data.get("tool") or "tool"),
            "seconds": round(time.time() - started, 2),
            "detail": detail(data),
        }
        with open(log_path(session), "a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry) + "\n")


def selftest():
    session = f"timing-selftest-{time.time_ns()}"
    count = 32

    def invoke(phase, number, **fields):
        data = {"session_id": session, "tool_use_id": f"call-{number}", "tool_name": "Bash", "tool_input": {"command": f"call {number}"}, **fields}
        return subprocess.run([sys.executable, "-m", "tools.timing", phase], cwd=ROOT, input=json.dumps(data), capture_output=True, text=True, encoding="utf-8")

    try:
        for agent in set(ROLES.values()):
            for tool in ("Read", "Bash", "Write", "Agent", "WebSearch", "mcp__test__call"):
                if invoke("start", tool, agent_type=agent, tool_name=tool).returncode != 2 or pending_path(session).exists():
                    fail(f"timing selftest failed: {agent} can call {tool}")
        with ThreadPoolExecutor(max_workers=count) as executor:
            results = list(executor.map(lambda number: invoke("start", number), range(count)))
            results += list(executor.map(lambda number: invoke("end", number), range(count)))
            results += list(executor.map(lambda number: invoke("end", number), range(count)))
        errors = [result.stderr for result in results if result.returncode]
        if errors:
            fail("timing selftest failed:\n" + "\n".join(errors))
        entries = [json.loads(line) for line in log_path(session).read_text(encoding="utf-8").splitlines()]
        if len(entries) != count or {entry["detail"] for entry in entries} != {f"call {number}" for number in range(count)}:
            fail("timing selftest failed: concurrent hooks lost or duplicated a call")
    finally:
        log_path(session).unlink(missing_ok=True)
        pending_path(session).unlink(missing_ok=True)
    print(f"timing selftest passed: excerpt workers denied, {count} concurrent calls, duplicate ends ignored")


def report(path=None):
    if path is None:
        logs = sorted((item for item in LOG_DIR.glob("*.jsonl") if item.name != "agent-runs.jsonl"), key=lambda item: item.stat().st_mtime) if LOG_DIR.exists() else []
        if not logs:
            fail(f"no timing log in {LOG_DIR}")
        path = logs[-1]
    entries = [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]
    print(f"{path}: {len(entries)} calls")
    totals, counts, longest = Counter(), Counter(), Counter()
    for entry in entries:
        totals[entry["tool"]] += entry["seconds"]
        counts[entry["tool"]] += 1
        longest[entry["tool"]] = max(longest[entry["tool"]], entry["seconds"])
    print("\n| Tool | Calls | Seconds | Longest |\n|---|---|---|---|")
    for tool_name, seconds in totals.most_common():
        print(f"| {tool_name} | {counts[tool_name]} | {seconds:.0f} | {longest[tool_name]:.0f} |")
    print(f"\n| Slowest {SLOWEST} | Seconds | Call |\n|---|---|---|")
    for entry in sorted(entries, key=lambda item: -item["seconds"])[:SLOWEST]:
        print(f"| {entry['at']} | {entry['seconds']:.0f} | {entry['tool']}: {entry['detail']} |")


def run(args):
    if args == ["start"]:
        return start()
    elif args == ["end"]:
        end()
    elif args[:1] == ["report"] and len(args) <= 2:
        report(*args[1:])
    elif args == ["selftest"]:
        selftest()
    else:
        fail("usage: python -m tools.timing start | end | report [<log>] | selftest")


if __name__ == "__main__":
    main(run)
