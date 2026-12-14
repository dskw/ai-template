import json
import os
import subprocess
import tempfile
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from tools._lib import Fail, fail
from tools.benchmarks.codex import invoke, preflight, run


def selftest():
    cases, calls = {}, []
    version, login = "codex-cli 0.177.4", "Logged in using ChatGPT"
    model, effort = "gpt-6-luna", "medium"
    prompt = "Private excerpt.\nReturn only \u00fc."
    thread = dict(type="thread.started", thread_id="private")
    turn = dict(type="turn.started")
    message = dict(id="item_0", type="agent_message", text="\u00fc")
    usage = dict(input_tokens=42, cached_input_tokens=20, cache_write_input_tokens=7, output_tokens=13,
                 reasoning_output_tokens=4, detail="private")

    def events(start=thread, begin=turn, item=message, counts=usage, **extra):
        records = [start, begin, dict(type="item.completed", item=item), dict(type="turn.completed", usage=counts, **extra)]
        return "\n".join(map(json.dumps, records))

    def command(args, *, input, cwd, env, **options):
        if not Path(cwd).is_dir() or list(Path(cwd).iterdir()) or options.get("shell"):
            fail("Codex must start in an empty directory without a shell")
        calls.append((args, input, cwd, env, options))
        if args[1:] == ["--version"]:
            return subprocess.CompletedProcess(args, 0, version + "\n", "")
        if args[1:] == ["login", "status"]:
            return subprocess.CompletedProcess(args, 0, "", login + "\n")
        if isinstance(output, Exception):
            raise output
        return subprocess.CompletedProcess(args, code, output, error)

    def rejected(name, *args):
        try:
            invoke(*args)
        except Fail as exc:
            cases[name] = "private" not in str(exc).lower()
        else:
            cases[name] = False

    with tempfile.TemporaryDirectory() as folder, patch("subprocess.run", side_effect=command), \
            patch.dict(os.environ, {"TEMP": folder, "SECRET": "private", "CODEX_THREAD_ID": "private"}, clear=True):
        exe = Path(folder) / "codex.exe"
        exe.touch()
        request = (exe, model, effort, prompt, 120)
        output, code, error = events(), 0, ""
        info = preflight(exe, model)
        cases["login"] = info == dict(version="0.177.4", authMethod="chatgpt", requested_model=model)
        result = invoke(*request)
        cases["usage"] = result == dict(model=None, effort=None, answer="\u00fc", tokens=55, input=22, cache_read=20,
                                        cache_write=7, output=13, reasoning_output=4,
                                        allowance=dict(five_hour=None, seven_day=None))
        args, data, cwd, child, options = calls[-1]
        cases["stdin"] = (data == prompt and args[-1] == "-" and options["timeout"] == 120
                          and all("private" not in arg.lower() for arg in args))
        cases["fresh process"] = (not Path(cwd).exists() and args[:2] == [str(exe), "exec"]
                                  and "SECRET" not in child and "CODEX_THREAD_ID" not in child)
        cases["controls"] = (args[args.index("--model") + 1] == model and 'model_reasoning_effort="medium"' in args
                             and args[args.index("--sandbox") + 1] == "read-only" and
                             {"--ephemeral", "--ignore-user-config", "--ignore-rules", "--skip-git-repo-check", "--json",
                              'forced_login_method="chatgpt"', 'approval_policy="never"', "mcp_servers={}",
                              "features.hooks=false", "features.shell_tool=false", "features.plugins=false",
                              "features.unified_exec=false", "features.shell_snapshot=false", "features.multi_agent_v2=false",
                              "features.memories=false", 'web_search="disabled"', "project_doc_max_bytes=0"} <= set(args))
        snapshot = dict(primary=dict(window_minutes=10080, used_percent=0, resets_at=1800400000),
                        secondary=dict(window_minutes=300, used_percent=12.5, resets_at=1800000000), detail="private")
        output = events(item=dict(message, model=model), counts=dict(usage, total_tokens=55),
                        rate_limits=snapshot, reasoning_effort=effort)
        result = invoke(*request)
        cases["observations"] = result["model"] == model and result["effort"] == effort
        cases["windows"] = result["allowance"] == dict(five_hour=dict(used_pct=12.5, reset=1800000000),
                                                       seven_day=dict(used_pct=0, reset=1800400000))
        output = events(counts={"input_tokens": 4}, rate_limits=dict(primary=dict(snapshot["primary"], window_minutes=60),
                                                                    secondary=dict(snapshot["secondary"], used_percent=101)))
        result = invoke(exe, "gpt-6.2-sol", "high", prompt, 120)
        cases["unknowns"] = (all(result[key] is None for key in ("tokens", "input", "cache_read", "cache_write",
                                                                 "output", "reasoning_output", "model", "effort"))
                             and result["allowance"] == dict(five_hour=None, seven_day=None))
        cases["fresh directory"] = len(set(call[2] for call in calls)) == len(calls)
        before = len(calls)
        for key in ("OPENAI_API_KEY", "OPENAI_BASE_URL", "AZURE_OPENAI_ENDPOINT", "CODEX_API_KEY", "CODEX_HOME",
                    "CODEX_BASE_URL", "CODEX_MODEL_PROVIDER"):
            with patch.dict(os.environ, {key: "private"}):
                rejected(key, *request)
        rejected("relative path", "codex.exe", *request[1:])
        rejected("model", exe, "--private", effort, prompt, 120)
        rejected("effort", exe, model, None, prompt, 120)
        rejected("timeout", exe, model, effort, prompt, float("nan"))
        for index, value in enumerate(("", "/resume", "@private", "private\0", "\ud800", "x" * (1024**2 + 1))):
            rejected(f"prompt {index}", exe, model, effort, value, 120)
        cases["before launch"] = len(calls) == before
        saved_version, saved_login = version, login
        version = "codex-cli 0.177.3"
        rejected("wrong version", *request)
        version = saved_version
        for index, login in enumerate(("Not logged in", "Logged in using API key private", saved_login + "\nprivate")):
            rejected(f"login {index}", *request)
        login = saved_login
        cases["before inference"] = not any(call[1] for call in calls[before:])
        for name, output in {
            "wrong model": events(start=dict(thread, model="private")),
            "mixed models": events(item=dict(message, model=model), model="private"),
            "wrong effort": events(item=dict(message, effort="high")),
            "mixed efforts": events(begin=dict(turn, model_reasoning_effort="high"), effort=effort),
            "tool": events(item=dict(message, type="command_execution")),
            "MCP": events(item=dict(message, type="mcp_tool_call")),
            "plugins": events(plugins=["private"]),
            "provider": events(model_provider="private"),
            "API": events(auth_mode="api_key"),
            "overage": events(is_using_overage=True),
            "error": events(error="private"),
            "empty answer": events(item=dict(message, text=" ")),
            "no start": events().split("\n", 1)[1],
            "no result": events().rsplit("\n", 1)[0],
            "duplicate turn": events() + "\n" + events(),
            "invalid sequence": events(start=turn, begin=thread),
            "unexpected": events() + '\n{"type":"private"}',
            "duplicate key": events().replace('"thread_id":', '"type":"private","thread_id":'),
            "invalid JSON": "private",
            "invalid usage": events(counts="private"),
            "cache subset": events(counts=dict(usage, cached_input_tokens=43)),
            "reasoning subset": events(counts=dict(usage, reasoning_output_tokens=14)),
            "inconsistent total": events(counts=dict(usage, total_tokens=54)),
            "overflow": events(counts=dict(usage, input_tokens=2**63 - 1)),
            "duplicate windows": events(rate_limits=dict(snapshot, primary=snapshot["secondary"])),
            "OS failure": OSError("private"),
            "CLI timeout": subprocess.TimeoutExpired(["private"], 120),
        }.items():
            rejected(name, *request)
        for index, value in enumerate((-1, True, 2**63, 1.1, "private", float("nan"))):
            output = events(counts=dict(usage, output_tokens=value))
            rejected(f"count {index}", *request)
        output, error = events(), "private"
        rejected("stderr", *request)
        code, error = 1, ""
        rejected("exit code", *request)
        with patch("subprocess.Popen") as launch:
            process = launch.return_value.__enter__.return_value
            limits = dict(primary=dict(windowDurationMins=300, usedPercent=0, resetsAt=1800000000),
                          secondary=dict(windowDurationMins=10080, usedPercent=15.5, resetsAt=1800400000),
                          credits="private")
            ready = dict(id=1, result=dict(userAgent="private"))
            response = dict(id=2, result=dict(rateLimits=limits, detail="private"))

            def meter(*records):
                process.stdin = StringIO()
                process.stdout = StringIO("\n".join(map(json.dumps, records)) + "\n")
                with redirect_stdout(StringIO()) as text:
                    run(["--cli", str(exe)])
                return json.loads(text.getvalue())

            before = len(calls)
            result = meter(ready, {"method": "account/updated"}, response)
            cases["meter only"] = result == dict(five_hour=dict(used_pct=0, reset=1800000000),
                                                 seven_day=dict(used_pct=15.5, reset=1800400000))
            args = launch.call_args.args[0]
            options = launch.call_args.kwargs
            cases["meter process"] = (args[:4] == [str(exe), "app-server", "--listen", "stdio://"]
                                      and {"features.hooks=false", "features.plugins=false", "features.apps=false",
                                           "mcp_servers={}"} <= set(args) and "SECRET" not in options["env"]
                                      and not Path(options["cwd"]).exists() and process.kill.called)
            requests = list(map(json.loads, process.stdin.getvalue().splitlines()))
            cases["meter without a turn"] = (len(calls) == before + 2 and not any(call[1] for call in calls[before:])
                                             and [row["method"] for row in requests] ==
                                             ["initialize", "initialized", "account/rateLimits/read"]
                                             and [row.get("id") for row in requests] == [1, None, 2]
                                             and set(requests[0]["params"]["clientInfo"]) == {"name", "title", "version"})
            partial = dict(id=2, result=dict(rateLimits=dict(primary=limits["primary"])))
            cases["meter partial"] = meter(ready, partial) == dict(five_hour=result["five_hour"], seven_day=None)
            for name, records in {
                "meter missing reply": [ready],
                "meter error": [ready, dict(id=2, error="private")],
                "meter missing limits": [ready, dict(id=2, result={})],
                "meter order": [response, ready],
                "meter bool id": [dict(ready, id=True), response],
                "meter login": [ready, response],
            }.items():
                previous = launch.call_count
                if name == "meter login":
                    login = "Logged in using API key private"
                try:
                    meter(*records)
                except Fail as exc:
                    cases[name] = "private" not in str(exc) and (name != "meter login" or launch.call_count == previous)
                else:
                    cases[name] = False
    failures = [name for name, passed in cases.items() if not passed]
    if failures:
        fail("Codex benchmark selftest failed on " + ", ".join(failures))
    print(f"Codex benchmark selftest passed {len(cases)} checks")


if __name__ == "__main__":
    selftest()
