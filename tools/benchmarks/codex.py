import argparse
import json
import os
import re
import subprocess
import tempfile
import threading
from pathlib import Path

from tools._lib import Fail, fail, main, system_temp
from tools.agent_report import count, rate_limits
from tools.benchmarks.claude import _OS_KEYS, validate_prompt
from tools.benchmarks.trials import WINDOWS
from tools.provider import EFFORTS
from tools.routing import unique


MODELS = ("gpt-6-luna", "gpt-6.2-sol")
_VERSION = "0.177.4"
_SETTINGS = [
    "-c", 'approval_policy="never"', "-c", 'forced_login_method="chatgpt"',
    "-c", 'web_search="disabled"', "-c", "project_doc_max_bytes=0", "-c", "mcp_servers={}", "-c", "plugins={}",
    "-c", 'developer_instructions="Answer only the supplied question. Use no tools."',
    "-c", "features.shell_tool=false", "-c", "features.shell_snapshot=false", "-c", "features.unified_exec=false",
    "-c", "features.memories=false", "-c", "features.hooks=false", "-c", "features.apps=false",
    "-c", "features.plugins=false", "-c", "features.multi_agent_v2=false",
]


def _command(executable, args):
    path = Path(executable)
    if not path.is_absolute() or path.name.lower() not in ("codex.exe", "codex") or not path.is_file():
        fail("Specify an absolute path to the Codex executable")
    for key, value in os.environ.items():
        name = key.upper()
        if value and (name.startswith(("OPENAI_", "AZURE_OPENAI_")) or name in {
            "CODEX_API_KEY", "CODEX_HOME", "CODEX_BASE_URL", "CODEX_MODEL", "CODEX_MODEL_PROVIDER", "CODEX_AUTH_TOKEN",
        }):
            fail("Remove Codex authentication, model and provider overrides before running the benchmark")
    env = {key: value for key, value in os.environ.items() if key.upper() in _OS_KEYS}
    return [str(path), *args], env


def _run(executable, args, timeout, prompt=""):
    command, env = _command(executable, args)
    try:
        with tempfile.TemporaryDirectory(dir=system_temp()) as folder:
            result = subprocess.run(command, input=prompt, encoding="utf-8", capture_output=True,
                                    cwd=folder, env=env, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise Fail("Codex CLI timed out") from None
    except (OSError, ValueError, OverflowError):
        raise Fail("Cannot run the Codex CLI or read its output") from None
    if result.returncode or len(result.stdout) + len(result.stderr) > 16 * 1024**2:
        fail("Codex CLI failed or exceeded the output limit")
    if not prompt:
        return (result.stdout + "\n" + result.stderr).strip()
    if result.stderr.strip():
        fail("Codex reported an unexpected diagnostic")
    return result.stdout.strip()


def _subscription(executable):
    if _run(executable, ["--version"], 30) != "codex-cli " + _VERSION:
        fail("Expected Codex CLI " + _VERSION)
    if _run(executable, ["login", "status"], 30) != "Logged in using ChatGPT":
        fail("Codex requires a ChatGPT login without an API key")


def preflight(executable, model):
    if model not in MODELS:
        fail("Unsupported Codex model")
    _subscription(executable)
    return dict(version=_VERSION, authMethod="chatgpt", requested_model=model)


def _usage(usage):
    if not isinstance(usage, dict):
        fail("Codex returned an invalid usage record")

    def tokens(key):
        value = usage.get(key)
        if value is not None and count(value) is None:
            fail("Codex returned an invalid token count")
        return value

    sent, output = tokens("input_tokens"), tokens("output_tokens")
    cache, written = tokens("cached_input_tokens"), tokens("cache_write_input_tokens")
    reasoning, total = tokens("reasoning_output_tokens"), tokens("total_tokens")
    if sent is not None and cache is not None and cache > sent:
        fail("Codex reported more cached tokens than input tokens")
    if output is not None and reasoning is not None and reasoning > output:
        fail("Codex reported more reasoning tokens than output tokens")
    if sent is not None and output is not None:
        if total not in (None, sent + output) or count(sent + output) is None:
            fail("Codex reported an inconsistent token total")
        total = sent + output
    if total == 0:
        fail("Codex returned an empty token total")
    return dict(tokens=total, input=sent - cache if None not in (sent, cache) else None,
                output=output, cache_read=cache, cache_write=written, reasoning_output=reasoning)


def _allowance(snapshot, app=False):
    windows = dict.fromkeys(WINDOWS)
    for window in (rate_limits(snapshot, app) or {}).values():
        key = {300: "five_hour", 10080: "seven_day"}.get(window["window_minutes"])
        if key and window["used_percent"] is not None and window["resets_at"]:
            if windows[key] is not None:
                fail("Codex returned duplicate allowance windows")
            windows[key] = dict(used_pct=window["used_percent"], reset=window["resets_at"])
    return windows


def _object(line):
    try:
        record = json.loads(line, object_pairs_hook=unique, parse_constant=lambda _: fail("Invalid Codex number"))
    except (ValueError, RecursionError):
        raise Fail("Codex returned invalid JSON") from None
    if not isinstance(record, dict):
        fail("Codex returned an invalid record")
    return record


def _read_limits(process):
    client = dict(name="benchmark", title="Benchmark", version="1.0.0")
    for request in (dict(id=1, method="initialize", params=dict(clientInfo=client)),
                    dict(method="initialized"), dict(id=2, method="account/rateLimits/read")):
        process.stdin.write(json.dumps(request) + "\n")
        process.stdin.flush()
        if "id" not in request:
            continue
        while True:
            line = process.stdout.readline(1024**2 + 1)
            if not line or len(line) > 1024**2:
                fail("Codex did not return a valid response within the meter limits")
            reply = _object(line)
            if "id" not in reply and isinstance(reply.get("method"), str) and "error" not in reply:
                continue
            result = reply.get("result")
            if (count(reply.get("id")) != request["id"] or "error" in reply or "method" in reply
                    or not isinstance(result, dict)):
                fail("Codex rejected the allowance request")
            break
    if not isinstance(result.get("rateLimits"), dict):
        fail("Codex omitted the account limits")
    return _allowance(result["rateLimits"], app=True)


def _meter(executable):
    _subscription(executable)
    command, env = _command(executable, ["app-server", "--listen", "stdio://", *_SETTINGS])
    try:
        with tempfile.TemporaryDirectory(dir=system_temp()) as folder, subprocess.Popen(
            command, cwd=folder, env=env, encoding="utf-8", stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        ) as process:
            timeout = threading.Timer(30, process.kill)
            timeout.start()
            try:
                return _read_limits(process)
            finally:
                timeout.cancel()
                process.kill()
    except (OSError, ValueError):
        raise Fail("Cannot read the Codex subscription allowance") from None


def _reply(output, model, effort):
    observed = actual = answer = usage = snapshot = None
    expected = "thread.started"
    for line in output.split("\n"):
        event = _object(line)
        if event.get("type") != expected or not expected:
            fail("Unexpected Codex CLI event")
        if ("item" in event and expected != "item.completed") or ("usage" in event and expected != "turn.completed"):
            fail("Unexpected Codex CLI payload")
        if expected == "thread.started":
            expected = "turn.started"
        elif expected == "turn.started":
            expected = "item.completed"
        elif expected == "item.completed":
            item = event.get("item")
            if not isinstance(item, dict) or item.get("type") != "agent_message":
                fail("Codex requested a tool or returned unsupported content")
            answer = item.get("text")
            if not isinstance(answer, str) or not answer.strip() or re.search(r"[\0\ud800-\udfff]", answer):
                fail("Codex returned an invalid answer")
            expected = "turn.completed"
        else:
            usage = _usage(event.get("usage"))
            expected = None
        for record in (event, event.get("item", {}), event.get("usage", {})):
            if not isinstance(record, dict) or record.get("error") or record.get("is_error"):
                fail("Codex returned an invalid event")
            if any(record.get(key) for key in ("tools", "tool_calls", "mcp_servers", "plugins", "permission_denials")):
                fail("Codex reported a tool, plugin or permission request")
            if (record.get("model_provider") not in (None, "openai") or record.get("auth_mode") not in (None, "chatgpt")
                    or record.get("api_key") or record.get("api_key_source") or record.get("is_using_overage")):
                fail("Codex reported an unexpected login, provider or overage")
            if record.get("model") is not None:
                if record["model"] != model:
                    fail("Codex reported an unexpected model")
                observed = model
            for key in ("effort", "reasoning_effort", "model_reasoning_effort"):
                if record.get(key) is not None:
                    if record[key] != effort:
                        fail("Codex reported an unexpected effort")
                    actual = effort
            if record.get("rate_limits") is not None:
                snapshot = record["rate_limits"]
    if expected:
        fail("Codex omitted a required CLI event")
    return dict(model=observed, effort=actual, answer=answer, allowance=_allowance(snapshot), **usage)


def invoke(executable, model, effort, prompt, timeout):
    if effort not in EFFORTS:
        fail("Specify an explicit Codex effort")
    if type(timeout) not in (int, float) or not 0 < timeout <= 600:
        fail("Expected a timeout of up to 600 seconds")
    validate_prompt(prompt)
    preflight(executable, model)
    args = ["exec", "--ephemeral", "--ignore-user-config", "--ignore-rules", "--skip-git-repo-check",
            "--sandbox", "read-only", "--json", *_SETTINGS, "--model", model, "-c", f'model_reasoning_effort="{effort}"', "-"]
    return _reply(_run(executable, args, timeout, prompt), model, effort)


def selftest():
    from tools.benchmarks.codex_test import selftest as run
    run()


def run(args):
    if args == ["selftest"]:
        return selftest()
    parser = argparse.ArgumentParser(prog="python -m tools.benchmarks.codex", allow_abbrev=False,
                                     description="Read ChatGPT allowance windows. Use selftest for offline checks.")
    parser.add_argument("--cli", required=True, help="Absolute path to the Codex executable")
    print(json.dumps(_meter(parser.parse_args(args).cli)))


if __name__ == "__main__":
    main(run)
