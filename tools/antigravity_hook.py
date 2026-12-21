"""Hook entry of Antigravity. It maps the hook input of this provider to the input that the hook tools read, runs
one hook tool and maps its result to the JSON answer of this provider.

Usage: python -m tools.antigravity_hook <tool> [argument ...] | ask | selftest
"""

import json
import re
import subprocess
import sys

from tools._lib import ROOT, TOOL_COMMIT, fail, hook_input, main

TOOLS = {"read_file": "Read", "write_file": "Write", "edit_file": "Edit", "run_command": "Bash"}
ARGUMENTS = {"Path": "file_path", "Content": "content", "Target": "old_string", "Replacement": "new_string", "CommandLine": "command"}
# a command that passes an answer of the user, or that reaches a guarded write without one, as D1507 names it
ASK = re.compile(rf"--answer[\s=]|{re.escape(TOOL_COMMIT)}|\bimport tools\b|\bfrom tools[. ]")
ASK_REASON = "This command passes an answer of the user or reaches a guarded write. The user approves it."


def mapped(data):
    """The hook input in the form that the hook tools read."""
    call = data.get("toolCall") or {}
    arguments = call.get("args") or {}
    values = {ARGUMENTS.get(key, key): value for key, value in arguments.items()}
    first, last = arguments.get("StartLine"), arguments.get("EndLine")
    if isinstance(first, int):
        values["offset"] = first
        if isinstance(last, int):
            values["limit"] = last - first + 1
    return {
        "hook_event_name": data.get("hookEventName"),
        "provider": "antigravity",
        "session_id": data.get("conversationId"),
        "cwd": data.get("cwd"),
        "tool_use_id": call.get("id"),
        "tool_name": TOOLS.get(call.get("name"), call.get("name")),
        "tool_input": values,
    }


def message(text):
    return {"injectSteps": [{"systemMessage": {"systemMessage": text}}]}


def answer(event, code, output, error):
    """The answer of this provider for the result of a hook tool."""
    text = (error + output).strip()
    if event == "PreToolUse":
        return {"decision": "deny", "reason": text or "The hook refused the call."} if code else {}
    if event == "SessionStart":
        return message(output.strip()) if output.strip() else {}
    return message(text) if code and text else {}


def ask(data):
    command = str(mapped(data)["tool_input"].get("command", ""))
    return {"decision": "ask", "reason": ASK_REASON} if ASK.search(command) else {}


def run(args):
    if args == ["selftest"]:
        return selftest()
    if not args or not re.fullmatch(r"\w+", args[0]):
        fail("usage: python -m tools.antigravity_hook <tool> [argument ...] | ask | selftest")
    data = hook_input()
    if args == ["ask"]:
        print(json.dumps(ask(data)))
        return 0
    result = subprocess.run(
        [sys.executable, "-m", f"tools.{args[0]}", *args[1:]],
        cwd=ROOT,
        input=json.dumps(mapped(data)).encode("utf-8"),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    output = result.stdout.decode("utf-8", errors="replace")
    error = result.stderr.decode("utf-8", errors="replace")
    print(json.dumps(answer(data.get("hookEventName"), result.returncode, output, error)))
    return 0


def selftest():
    write = {"hookEventName": "PreToolUse", "conversationId": "c1", "toolCall": {"id": "t1", "name": "write_file", "args": {"Path": "a.md", "Content": "x"}}}
    read = {"toolCall": {"name": "read_file", "args": {"Path": "a.md", "StartLine": 5, "EndLine": 8}}}

    def command(line):
        return {"toolCall": {"name": "run_command", "args": {"CommandLine": line}}}

    cases = [
        ("a write maps to the input of the hook tools", mapped(write)["tool_name"] == "Write" and mapped(write)["tool_input"] == {"file_path": "a.md", "content": "x"}),
        ("a read maps its line range", mapped(read)["tool_input"]["offset"] == 5 and mapped(read)["tool_input"]["limit"] == 4),
        ("a refused write is denied with the error text", answer("PreToolUse", 2, "", "Generated file.\n") == {"decision": "deny", "reason": "Generated file."}),
        ("an allowed command gets an empty answer", answer("PreToolUse", 0, "", "") == {} and ask(command("git status")) == {}),
        ("a command with an answer of the user is asked", ask(command("python -m tools.step_close S01 --answer yes")).get("decision") == "ask"),
        ("a command with the variable of a tool commit is asked", ask(command(f"{TOOL_COMMIT}=1 git commit")).get("decision") == "ask"),
        ("a session start injects the output", answer("SessionStart", 0, "no active plan\n", "") == message("no active plan")),
        ("a failed check after a write injects its text", answer("PostToolUse", 1, "", "lint failed\n") == message("lint failed")),
        ("a passed check after a write stays silent", answer("PostToolUse", 0, "ok\n", "") == {}),
    ]
    failures = [title for title, passed in cases if not passed]
    if failures:
        fail("antigravity_hook selftest failed:\n" + "\n".join(failures))
    print(f"antigravity_hook selftest passed: {len(cases)} checks")
    return 0


if __name__ == "__main__":
    main(run)
