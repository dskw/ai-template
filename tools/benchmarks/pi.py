import json
import math
import os
import re
import subprocess
import tempfile
from http.client import HTTPException
from pathlib import Path

from tools import local_status
from tools._lib import Fail, fail, system_temp
from tools.agent_report import count
from tools.benchmarks.claude import validate_prompt as validate_excerpt
from tools.routing import PI_CONTEXT, PI_MODEL, PI_PROVIDER, pi_profile, unique


def validate_prompt(prompt):
    validate_excerpt(prompt)
    if prompt.lstrip().startswith("!"):
        fail("Use a plain excerpt without a shell command")


def validate_model(model):
    if model != PI_MODEL:
        fail("Pi requires the exact portable Strata model")


def _observed(model):
    try:
        data = local_status.status(local_status.STRATA, "/v1/status")
        local_status.strata_report(data, model, PI_CONTEXT)
    except (OSError, HTTPException, ValueError, RuntimeError):
        raise Fail("Cannot verify the local Strata service") from None
    return data["model"]


def _run(executable, model, args, timeout, prompt=""):
    validate_model(model)
    path = Path(executable)
    if (not path.is_absolute() or path.as_posix().startswith("//") or path.name.lower() not in ("pi", "pi.cmd")
            or re.search(r'[&|<>^%!"\r\n]', str(path)) or not path.is_file()):
        fail("Specify an absolute local path to the portable Pi launcher")
    pi_profile({"PI_CODING_AGENT_DIR": str(path.parent / "agent")})
    allowed = ("SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "COMSPEC", "PATHEXT")
    env = {key: value for key, value in os.environ.items() if key.upper() in allowed}
    try:
        with tempfile.TemporaryDirectory(dir=system_temp()) as folder:
            _observed(model)
            try:
                result = subprocess.run([str(path), *args], input=prompt, encoding="utf-8", capture_output=True,
                                        cwd=folder, env=env, timeout=timeout, shell=False)
            finally:
                observed = _observed(model)
    except subprocess.TimeoutExpired:
        raise Fail("Pi CLI timed out") from None
    except (OSError, ValueError, OverflowError):
        raise Fail("Cannot run the Pi CLI or read its output") from None
    if result.returncode or result.stderr.strip() or len(result.stdout) > 16 * 1024**2:
        fail("Pi CLI failed or exceeded its output limit")
    return result.stdout.strip(), observed


def preflight(executable, model):
    version, _ = _run(executable, model, ["--version"], 30)
    if version != "1.10.0":
        fail("Expected Pi CLI 1.10.0")
    return {"version": version}


def _usage(tokens):
    tokens = tokens if isinstance(tokens, dict) else {}
    usage = dict(input=count(tokens.get("input")), output=count(tokens.get("output")),
                 cache_read=count(tokens.get("cacheRead")), cache_write=count(tokens.get("cacheWrite")))
    measured = sum(value for value in usage.values() if value is not None)
    total = count(tokens.get("totalTokens"))
    if "totalTokens" not in tokens and None not in usage.values():
        total = count(measured)
    if total is not None and (measured > total or (None not in usage.values() and total != measured)):
        total = None
    reasoning = count(tokens.get("reasoning"))
    if usage["output"] is not None and reasoning is not None and reasoning > usage["output"]:
        reasoning = None
    return dict(tokens=total or None, reasoning_output=reasoning, **usage)


def _response(output):
    message = None
    for line in output.split("\n"):
        try:
            event = json.loads(line, object_pairs_hook=unique)
        except (ValueError, RecursionError):
            raise Fail("Pi CLI returned invalid JSON") from None
        if not isinstance(event, dict) or event.get("error"):
            fail("Pi CLI returned an error or invalid event")
        event_type = event.get("type")
        if event_type == "message_end" and isinstance(event.get("message"), dict):
            completed = event["message"]
            if completed.get("role") == "user" and message is None:
                continue
            if completed.get("role") != "assistant" or message is not None:
                fail("Expected one Pi answer without tool results")
            message = completed
        elif event_type == "message_update":
            delta = event.get("assistantMessageEvent")
            if (not isinstance(delta, dict) or delta.get("type") not in
                    ("text_start", "text_delta", "text_end", "thinking_start", "thinking_delta", "thinking_end")):
                fail("Pi CLI returned an unexpected message update")
        elif (event_type not in ("session", "agent_start", "turn_start", "message_start", "turn_end", "agent_end", "agent_settled")
              or event.get("toolResults") or event.get("willRetry") or event.get("aborted")):
            fail("Pi CLI returned a tool request, retry or unexpected event")
    if (message is None or message.get("provider") != PI_PROVIDER or message.get("model") != PI_MODEL
            or message.get("stopReason") != "stop" or not isinstance(message.get("content"), list)):
        fail("Pi CLI returned an unexpected model or incomplete answer")
    answer = []
    for block in message["content"]:
        if not isinstance(block, dict) or block.get("type") not in ("text", "thinking"):
            fail("Pi CLI returned an unexpected content block")
        if block["type"] == "text":
            if not isinstance(block.get("text"), str):
                fail("Pi CLI returned invalid text")
            answer.append(block["text"])
    text = "".join(answer)
    if not text.strip() or re.search(r"[\0\ud800-\udfff]", text):
        fail("Pi CLI returned an empty or invalid answer")
    return dict(answer=text, **_usage(message.get("usage")))


def invoke(executable, model, effort, prompt, timeout):
    if effort is not None:
        fail("Pi local benchmarks require an unset effort")
    if type(timeout) not in (int, float) or not math.isfinite(timeout) or timeout <= 0:
        fail("Expected a positive timeout in seconds")
    validate_prompt(prompt)
    args = ["--no-session", "--no-context-files", "--no-skills", "--no-extensions", "--no-mcp",
            "--no-approve", "--no-tools", "--mode", "json", "-p"]
    output, observed = _run(executable, model, args, timeout, prompt)
    return dict(model=observed, effort=None, **_response(output))


def selftest():
    from tools.benchmarks.pi_test import selftest as run
    run()
