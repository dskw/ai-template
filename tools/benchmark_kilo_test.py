import json
import os
import subprocess
import tempfile
from pathlib import Path
from unittest.mock import patch

from tools._lib import Fail, fail
from tools.benchmark_kilo import invoke, preflight


def selftest():
    cases, calls, sequence = {}, [], []
    model = "Qwen3-Example"
    loaded = dict(service="strata", loaded=True, model=model, context=dict(native=262144, max_positions=262144),
                  concurrency=dict(serving=1))
    alias = "local-llamacpp/strata"
    prompt = "Read this plain excerpt.\n'private' \u00fc"
    usage = dict(total=2455, input=2430, output=2, reasoning=12, cache=dict(read=8, write=3))

    def event(kind, **data):
        return json.dumps(dict(type=kind, part=dict(type=kind.replace("_", "-"), **data)))

    def reply(tokens=usage, payload=None, reason="stop"):
        return "\n".join([event("step_start"), payload or event("text", text="yes"),
                          event("step_finish", reason=reason, tokens=tokens)])

    def command(args, *, input, cwd, env, shell, **kwargs):
        if shell or not cwd.is_dir() or list(cwd.iterdir()) or not Path(env["HOME"]).is_dir():
            fail("Kilo needs a fresh home and empty working directory without a shell")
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
                "KILO_CONFIG_CONTENT": "private", "OPENAI_API_KEY": "private", "HTTPS_PROXY": "private",
                "OPENCODE_CONFIG": "private", "NODE_OPTIONS": "private",
            }):
        response = connection.return_value.getresponse.return_value.__enter__.return_value
        response.status = 200
        response.read.side_effect = status
        exe = Path(folder) / "kilo.exe"
        exe.touch()
        before = after = loaded
        version, code, output, error = "7.8.40\n", 0, reply(), ""
        request = (exe, model, None, prompt, 90)
        cases["version"] = preflight(exe, model) == {"version": "7.8.40"}
        cases["usage"] = invoke(*request) == dict(model=model, effort=None, answer="yes", tokens=2455, input=2430,
                                                  output=14, reasoning_output=12, cache_read=8, cache_write=3)
        cases["status"] = (sequence == ["status", "cli", "status"] * 2 and
                           all(call.args == ("127.0.0.1", 8080) for call in connection.call_args_list) and
                           all(call.args == ("GET", "/v1/status") for call in connection.return_value.request.call_args_list))
        args, data, cwd, env = calls[-1]
        cases["stdin"] = data == prompt and args == [
            str(exe), "run", "--pure", "--format", "json", "--model", alias, "--title", "Local benchmark"]
        config = json.loads(env["KILO_CONFIG_CONTENT"])
        provider = config["provider"]["local-llamacpp"]
        cases["local only"] = (config["model"] == config["small_model"] == config["memory_model"] == alias and
                               config["enabled_providers"] == list(config["provider"]) == ["local-llamacpp"] and
                               list(provider["models"]) == ["strata"] and provider["npm"] == "@ai-sdk/openai-compatible" and
                               provider["options"]["baseURL"] == "http://127.0.0.1:8080/v1")
        cases["isolation"] = (not any("private" in value for value in env.values()) and not cwd.parent.exists() and
                              env["KILO_TELEMETRY_LEVEL"] == "off" and env["KILO_DISABLE_MODELS_FETCH"] == "1" and
                              config["permission"] == {"*": "deny"} and config["share"] == "disabled" and
                              config["autoupdate"] is False and config["plugin"] == [] and config["mcp"] == {})
        output = reply(dict(input=2430, output=2, reasoning=12, cache=dict(read=0, write=0)))
        cases["sum"] = invoke(*request)["tokens"] == 2444
        output = reply(None)
        unknown = invoke(*request)
        cases["unknown"] = unknown["tokens"] is unknown["input"] is unknown["output"] is None
        output = reply(dict(usage, total=2443))
        cases["inconsistent"] = invoke(*request)["tokens"] is None
        output = reply(dict(input=12, total=11))
        cases["impossible partial"] = invoke(*request)["tokens"] is None
        output = reply(dict(input=12, total=14))
        partial = invoke(*request)
        cases["partial"] = partial["tokens"] == 14 and partial["input"] == 12 and partial["output"] is None
        for value in (True, -1, 2**63, 1.5, None, "private"):
            output = reply(dict(input=5, output=value, reasoning=2, cache=dict(read=1, write=0)))
            answer = invoke(*request)
            cases[f"invalid {value}"] = answer["tokens"] is answer["output"] is None
        output = reply()
        previous = len(calls)
        for bad in ("/command", "!command", "Read @private", "", "a\0b", "\udfff", "a" * (1024**2 + 1)):
            rejected(f"prompt {len(cases)}", invoke, exe, model, None, bad, 90)
        rejected("wrong executable", preflight, "kilo.cmd", model)
        rejected("alias", preflight, exe, alias)
        rejected("effort", invoke, exe, model, "high", prompt, 90)
        rejected("timeout argument", invoke, exe, model, None, prompt, float("nan"))
        for before in (dict(loaded, loaded=False), dict(loaded, model=model.lower()), {}):
            rejected(f"bad status {len(cases)}", invoke, *request)
        before = loaded
        response.status = 503
        rejected("unavailable", invoke, *request)
        response.status = 200
        cases["refused before launch"] = len(calls) == previous
        after = dict(loaded, model="Qwen3-Other")
        rejected("changed model", invoke, *request)
        after = loaded
        version = "7.8.41 private"
        rejected("wrong version", preflight, exe, model)
        for name, output in {
            "malformed": "private",
            "empty answer": reply(payload=event("text", text=" ")),
            "duplicate key": '{"type":"private","type":"step_start"}',
            "tool call": reply(payload=event("tool_use", tool="private")),
            "tool stop": reply(reason="tool-calls"),
            "truncated": reply(reason="length"),
            "error": reply(payload=json.dumps(dict(type="error", error="private"))),
            "multiple sessions": reply() + "\n" + reply(),
            "missing stop": reply().rsplit("\n", 1)[0],
            "timeout": subprocess.TimeoutExpired(["private"], 90),
            "OS error": OSError("private"),
        }.items():
            rejected(name, invoke, *request)
            cases[name] &= sequence[-3:] == ["status", "cli", "status"]
        code, error, output = 1, "private", ""
        rejected("CLI failure", invoke, *request)
        cases["fresh state"] = len(set(call[3]["HOME"] for call in calls)) == len(calls)
    failures = [name for name, passed in cases.items() if not passed]
    if failures:
        fail("Kilo benchmark selftest failed on " + ", ".join(failures))
    print(f"Kilo benchmark selftest passed {len(cases)} checks")


if __name__ == "__main__":
    selftest()
