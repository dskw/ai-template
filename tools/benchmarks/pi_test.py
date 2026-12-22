import json
import os
import subprocess
import tempfile
from pathlib import Path
from unittest.mock import patch

from tools._lib import Fail, fail
from tools.benchmarks.pi import invoke, preflight
from tools.local_status import endpoint
from tools.routing import PI_CONTEXT, PI_MODEL, STRATA, sample_pi


def selftest():
    cases, calls, sequence = {}, [], []
    model = PI_MODEL
    loaded = dict(service="strata", loaded=True, model=model, context=dict(native=PI_CONTEXT, max_positions=PI_CONTEXT),
                  concurrency=dict(serving=1))
    prompt = "Read this plain excerpt.\n'private' \u00fc"
    usage = dict(totalTokens=2455, input=2430, output=14, reasoning=12, cacheRead=8, cacheWrite=3)

    def event(event_type, **data):
        return json.dumps(dict(type=event_type, **data))

    def reply(tokens=usage, **changes):
        content = [dict(type="thinking", thinking="private"), dict(type="text", text="y"), dict(type="text", text="es")]
        message = dict(role="assistant", provider="strata", model=model, stopReason="stop", usage=tokens, content=content)
        message.update(changes)
        return "\n".join([
            event("session"), event("agent_start"), event("turn_start"),
            event("message_start", message=dict(role="user")), event("message_end", message=dict(role="user", content=prompt)),
            event("message_start", message=dict(role="assistant")),
            event("message_update", assistantMessageEvent=dict(type="text_delta", delta="y"), usage=usage),
            event("message_end", message=message), event("turn_end", message=message, toolResults=[]),
            event("agent_end", messages=[message], willRetry=False), event("agent_settled", aborted=False),
        ])

    def command(args, *, input, cwd, env, shell, **kwargs):
        if shell or not Path(cwd).is_dir() or list(Path(cwd).iterdir()):
            fail("Pi needs an empty working directory without a shell")
        sequence.append("cli")
        calls.append((args, input, cwd, env))
        if args[1:] == ["--version"]:
            return subprocess.CompletedProcess(args, 0, version, "")
        if isinstance(output, Exception):
            raise output
        return subprocess.CompletedProcess(args, code, output, error)

    def rejected(name, function, *args):
        try:
            function(*args)
        except Fail as exc:
            cases[name] = "private" not in str(exc)
        else:
            cases[name] = False

    def status(limit):
        sequence.append("status")
        return json.dumps(after if sequence[-2:-1] == ["cli"] else before).encode("utf-8")

    with tempfile.TemporaryDirectory() as folder, patch("subprocess.run", side_effect=command), \
            patch("tools.local_status.HTTPConnection") as connection, patch.dict(os.environ, {
                "SECRET": "private", "PATH": "private", "HOME": "private", "USERPROFILE": "private",
                "PI_CODING_AGENT_DIR": "private", "OPENAI_API_KEY": "private", "HTTPS_PROXY": "private",
                "PI_CODING_AGENT_SESSION_DIR": "private", "NODE_OPTIONS": "private",
            }):
        response = connection.return_value.getresponse.return_value.__enter__.return_value
        response.status = 200
        response.read.side_effect = status
        exe = Path(folder) / "pi.cmd"
        sample_pi(exe.parent / "agent")
        exe.touch()
        before = after = loaded
        version, code, output, error = "1.10.0\n", 0, reply(), ""
        request = (exe, model, None, prompt, 90)
        cases["version"] = preflight(exe, model) == {"version": "1.10.0"}
        cases["usage"] = invoke(*request) == dict(model=model, effort=None, answer="yes", tokens=2455, input=2430,
                                                  output=14, reasoning_output=12, cache_read=8, cache_write=3)
        cases["status"] = (sequence == ["status", "cli", "status"] * 2 and
                           all(call.args == endpoint(STRATA) for call in connection.call_args_list) and
                           all(call.args == ("GET", "/v1/status") for call in connection.return_value.request.call_args_list))
        args, data, cwd, env = calls[-1]
        cases["stdin"] = data == prompt and args == [
            str(exe), "--no-session", "--no-context-files", "--no-skills", "--no-extensions", "--no-mcp",
            "--no-approve", "--no-tools", "--mode", "json", "-p"]
        cases["isolation"] = not any("private" in value for value in env.values()) and not Path(cwd).exists()
        output = event("message_end", message=dict(role="assistant", provider="strata", model=model, stopReason="stop",
                                                   content=[dict(type="text", text="yes")], usage=usage))
        cases["assistant only"] = invoke(*request)["answer"] == "yes"
        output = reply(dict(input=2430, output=14, reasoning=12, cacheRead=0, cacheWrite=0))
        cases["sum"] = invoke(*request)["tokens"] == 2444
        output = reply(None)
        unknown = invoke(*request)
        cases["unknown"] = unknown["tokens"] is unknown["input"] is unknown["output"] is None
        output = reply(dict(usage, totalTokens=2443))
        cases["inconsistent"] = invoke(*request)["tokens"] is None
        output = reply(dict(input=12, totalTokens=11))
        cases["impossible partial"] = invoke(*request)["tokens"] is None
        output = reply(dict(input=12, totalTokens=14))
        partial = invoke(*request)
        cases["partial"] = partial["tokens"] == 14 and partial["input"] == 12 and partial["output"] is None
        for value in (True, -1, 2**63, 1.5, None, "private"):
            output = reply(dict(input=5, output=value, cacheRead=1, cacheWrite=0))
            answer = invoke(*request)
            cases[f"invalid {value}"] = answer["tokens"] is answer["output"] is None
        output = reply()
        previous = len(calls)
        for bad in ("/command", "!command", "Read @private", "", "a\0b", "\udfff", "a" * (1024**2 + 1)):
            rejected(f"prompt {len(cases)}", invoke, exe, model, None, bad, 90)
        bare = exe.with_name("pi.exe")
        bare.touch()
        rejected("wrong executable", preflight, bare, model)
        rejected("relative path", preflight, "pi.cmd", model)
        rejected("other model", preflight, exe, "Qwen3-Other")
        sample_pi(exe.parent / "agent", baseUrl="https://example.org")
        rejected("wrong endpoint", preflight, exe, model)
        sample_pi(exe.parent / "agent")
        rejected("effort", invoke, exe, model, "high", prompt, 90)
        rejected("timeout argument", invoke, exe, model, None, prompt, float("nan"))
        for before in (dict(loaded, loaded=False), dict(loaded, model=model.upper()),
                       dict(loaded, context=dict(native=PI_CONTEXT, max_positions=65536)), {}):
            rejected(f"bad status {len(cases)}", invoke, *request)
        before = loaded
        response.status = 503
        rejected("unavailable", invoke, *request)
        response.status = 200
        cases["refused before launch"] = len(calls) == previous
        after = dict(loaded, model="Qwen3-Other")
        rejected("changed model", invoke, *request)
        after = loaded
        version = "1.10.1 private"
        rejected("wrong version", preflight, exe, model)
        for name, output in {
            "malformed": "private",
            "empty answer": reply(content=[dict(type="text", text=" ")]),
            "duplicate key": '{"type":"private","type":"session"}',
            "tool call": reply(content=[dict(type="toolCall", name="read")]),
            "tool event": event("tool_execution_start") + "\n" + reply(),
            "tool delta": event("message_update", assistantMessageEvent=dict(type="toolcall_start")) + "\n" + reply(),
            "tool stop": reply(stopReason="toolUse"),
            "truncated": reply(stopReason="length"),
            "error": event("error", error="private"),
            "aborted": reply().replace('"aborted": false', '"aborted": true'),
            "retry": reply().replace('"willRetry": false', '"willRetry": true'),
            "model": reply(model="Qwen3-Other"),
            "provider": reply(provider="other"),
            "multiple sessions": reply() + "\n" + reply(),
            "missing stop": event("session"),
            "timeout": subprocess.TimeoutExpired(["private"], 90),
            "OS error": OSError("private"),
        }.items():
            rejected(name, invoke, *request)
            cases[name] &= sequence[-3:] == ["status", "cli", "status"]
        code, error, output = 1, "private", ""
        rejected("CLI failure", invoke, *request)
        cases["fresh state"] = len(set(call[2] for call in calls)) == len(calls)
    failures = [name for name, passed in cases.items() if not passed]
    if failures:
        fail("Pi benchmark selftest failed on " + ", ".join(failures))
    print(f"Pi benchmark selftest passed {len(cases)} checks")


if __name__ == "__main__":
    selftest()
