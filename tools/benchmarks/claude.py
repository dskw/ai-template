import json
import math
import os
import re
import subprocess
import tempfile
from pathlib import Path

from tools._lib import Fail, fail, system_temp
from tools.agent_report import claude_total, count
from tools.benchmark import mismatches, valid
from tools.provider import EFFORTS
from tools.routing import unique


WINDOWS = ("five_hour", "seven_day")
_SETTINGS = ["--setting-sources", ""]
_ISOLATION = [
    *_SETTINGS, "--settings", json.dumps({"disableAllHooks": True, "enabledPlugins": {}, "autoMemoryEnabled": False}),
    "--strict-mcp-config", "--disable-slash-commands", "--no-chrome", "--tools", "", "--no-session-persistence",
    "--system-prompt", "Answer only the supplied question. Use no tools.",
]
_OS_KEYS = {
    "APPDATA", "COMSPEC", "HOME", "HOMEDRIVE", "HOMEPATH", "LOCALAPPDATA", "PATH", "PATHEXT", "SYSTEMDRIVE",
    "SYSTEMROOT", "TEMP", "TMP", "TMPDIR", "USERPROFILE", "WINDIR",
}


def _failure(detail):
    if re.search(r"\boverage|billing|credit balance|extra usage", detail, re.I):
        fail("Claude reported a billing or overage restriction")
    if re.search(r"rate[ -]?limit|rate_limit_error|too many requests|usage limit|hit your limit|\b429\b", detail, re.I):
        fail("Claude reported a rate or usage limit")
    if re.search(r"authenticat|not logged in|please log in|invalid api key|\b40[13]\b", detail, re.I):
        fail("Claude rejected the login")
    fail("Claude CLI failed")


def _run(executable, args, timeout, prompt=""):
    path = Path(executable)
    if not path.is_absolute() or path.name.lower() not in ("claude.exe", "claude") or not path.is_file():
        fail("Specify an absolute path to the Claude executable")
    if any(key.upper().startswith(("ANTHROPIC_", "CLAUDE_", "CLAUDECODE")) and value for key, value in os.environ.items()):
        fail("Remove Claude authentication, model and provider overrides before running the benchmark")
    env = {key: value for key, value in os.environ.items() if key.upper() in _OS_KEYS}
    env.update(DISABLE_AUTOUPDATER="1", CLAUDE_CODE_DISABLE_AUTO_MEMORY="1", CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1")
    try:
        with tempfile.TemporaryDirectory(dir=system_temp()) as folder:
            result = subprocess.run([str(path), *args], input=prompt, encoding="utf-8", capture_output=True,
                                    cwd=folder, env=env, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise Fail("Claude CLI timed out") from None
    except (OSError, ValueError, OverflowError):
        raise Fail("Cannot run the Claude CLI or read its output") from None
    if result.returncode or result.stderr.strip():
        _failure(result.stderr or result.stdout)
    if len(result.stdout) > 16 * 1024**2:
        fail("Claude CLI output exceeds the size limit")
    return result.stdout.strip()


def _object(text):
    try:
        value = json.loads(text, object_pairs_hook=unique)
    except (ValueError, RecursionError):
        raise Fail("Claude CLI returned invalid JSON") from None
    if not isinstance(value, dict):
        fail("Claude CLI returned an invalid record")
    return value


def _subscription(executable):
    status = _object(_run(executable, [*_SETTINGS, "auth", "status", "--json"], 30))
    if (status.get("loggedIn") is not True or status.get("authMethod") != "claude.ai"
            or status.get("apiProvider") != "firstParty" or status.get("subscriptionType") != "max"
            or status.get("apiKeySource") not in (None, "none")):
        fail("Claude requires an active first-party claude.ai Max subscription without an API key")
    return {"subscription": status["subscriptionType"], "authMethod": status["authMethod"], "apiProvider": status["apiProvider"]}


def preflight(executable):
    version = _run(executable, ["--version"], 30)
    match = re.fullmatch(r"(\d+\.\d+\.\d+)(?: \(Claude Code\))?", version)
    if not match:
        fail("Cannot identify the Claude CLI version")
    return {"version": match[1], **_subscription(executable)}


def validate_prompt(prompt):
    if (not isinstance(prompt, str) or not prompt.strip() or prompt.lstrip().startswith("/")
            or re.search(r"(?<!\S)@\S|[\0\ud800-\udfff]", prompt) or len(prompt.encode("utf-8")) > 1024**2):
        fail("Expected a plain excerpt without file references or commands, up to 1 MiB")


def _window(windows, name):
    window = windows.get(name) if isinstance(windows, dict) else None
    if not isinstance(window, dict):
        return None
    used = window.get("utilization")
    reset = count(window.get("resetsAt"))
    if valid(used, decimal=True) and used <= 1 and reset:
        return {"used_pct": used * 100, "reset": reset}
    return None


def invoke(executable, model, effort, prompt, timeout):
    if model not in ("haiku", "sonnet", "opus") or effort not in (*EFFORTS, None, "default"):
        fail("Unsupported Claude model or effort")
    if type(timeout) not in (int, float) or not math.isfinite(timeout) or timeout <= 0:
        fail("Expected a positive timeout in seconds")
    validate_prompt(prompt)
    _subscription(executable)
    args = [*_ISOLATION, "-p", "--model", model, "--output-format", "stream-json", "--verbose"]
    if effort not in (None, "default"):
        args.extend(["--effort", effort])
    output = _run(executable, args, timeout, prompt)
    init, result, observed, actual = None, None, None, None
    allowance = None
    for line in output.split("\n"):
        event = _object(line)
        event_type = event.get("type")
        if event.get("permission_denials"):
            fail("Claude reported a permission denial")
        if event.get("error") or event.get("is_error"):
            _failure(line)
        if event_type == "system" and event.get("subtype") in ("ui_invalidate", "thinking_tokens"):
            continue
        if event_type == "system" and event.get("subtype") == "init" and init is None:
            init = event
            plugins = init.get("plugins")
            if (init.get("tools") != [] or init.get("mcp_servers") != [] or init.get("apiKeySource") != "none"
                    or not isinstance(plugins, list) or any(not isinstance(p, dict) or p.get("path") != "builtin" for p in plugins)):
                fail("Claude did not confirm isolation from tools, MCP, external plugins and API keys")
        elif event_type == "rate_limit_event":
            rate = event.get("rate_limit_info")
            if not isinstance(rate, dict) or rate.get("status") != "allowed" or rate.get("isUsingOverage") is not False:
                fail("Claude reported a rate limit or possible overage")
            windows = rate.get("unifiedWindows")
            allowance = {key: _window(windows, key) for key in WINDOWS}
        elif event_type == "assistant":
            message = event.get("message")
            if not isinstance(message, dict) or message.get("role") != "assistant":
                fail("Invalid Claude assistant message")
            content = message.get("content")
            if (message.get("stop_reason") == "tool_use" or not isinstance(content, list)
                    or any(not isinstance(part, dict) or part.get("type") not in ("text", "thinking", "redacted_thinking")
                           for part in content)):
                fail("Claude requested a tool or returned unsupported content")
            name = message.get("model")
            match = mismatches([{"asked_model": model, "observed_model": name}], "model")
            if match["missing"] or match["mismatches"] or observed not in (None, name):
                fail("Claude returned a missing or unexpected model")
            observed = name
        elif event_type == "result" and result is None:
            result = event
            if result.get("subtype") != "success" or result.get("is_error") is not False or result.get("permission_denials") != []:
                _failure(line)
        else:
            fail("Unexpected Claude CLI event")
        for record in (event, event.get("message", {})):
            if isinstance(record, dict) and record.get("effort") is not None:
                level = record["effort"]
                if level not in EFFORTS or effort not in (None, "default", level) or actual not in (None, level):
                    fail("Claude reported an unexpected effort")
                actual = level
    if not init or not result or allowance is None or not observed:
        fail("Claude omitted initialization, model, rate status or result")
    models = result.get("modelUsage")
    if init.get("model") != observed or not isinstance(models, dict) or list(models) != [observed]:
        fail("Claude reported inconsistent model usage")
    info = models[observed]
    if not isinstance(info, dict) or info.get("provider") != "firstParty" or info.get("canonicalModel") != observed:
        fail("Claude did not confirm first-party model usage")
    answer = result.get("result")
    if not isinstance(answer, str) or not answer.strip():
        fail("Claude returned an empty answer")
    usage = result.get("usage")
    usage = usage if isinstance(usage, dict) else {}
    server = usage.get("server_tool_use", {})
    if (result.get("stop_reason") == "tool_use" or info.get("webSearchRequests")
            or not isinstance(server, dict) or any(server.values())):
        fail("Claude reported tool usage")
    creation = usage.get("cache_creation")
    creation = creation if isinstance(creation, dict) else {}
    counts = dict(input=count(usage.get("input_tokens")), output=count(usage.get("output_tokens")),
                  cache_read=count(usage.get("cache_read_input_tokens")), cache_write=count(usage.get("cache_creation_input_tokens")),
                  cache_write_1h=count(creation.get("ephemeral_1h_input_tokens")),
                  cache_write_5m=count(creation.get("ephemeral_5m_input_tokens")))
    price = info.get("costUSD") if info.get("costBasis") == "list" else None
    return dict(model=observed, effort=actual, tokens=claude_total(counts), answer=answer, **counts,
                list_usd=price if valid(price, decimal=True) else None, allowance=allowance)


def selftest():
    from tools.benchmarks.claude_test import selftest as run
    run()
