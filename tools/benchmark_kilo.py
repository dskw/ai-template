import json
import math
import os
import re
import subprocess
import tempfile
from http.client import HTTPException
from pathlib import Path

from tools import local_status
from tools._lib import Fail, fail
from tools.agent_report import count
from tools.benchmark import label
from tools.benchmark_claude import validate_prompt as validate_excerpt
from tools.providers.kilo import LOCAL_MODEL
from tools.routing import unique


def validate_prompt(prompt):
    validate_excerpt(prompt)
    if prompt.lstrip().startswith("!"):
        fail("Use a plain excerpt without a shell command")


def validate_model(model):
    if not label(model) or not re.fullmatch(r"(?:qwen/)?qwen[0-9][a-z0-9._+-]*", model, re.I):
        fail("Specify the exact versioned Qwen name from Strata")


def _observed(model):
    try:
        data = local_status.status(local_status.STRATA, "/v1/status")
        local_status.strata_report(data, model)
    except (OSError, HTTPException, ValueError, RuntimeError):
        raise Fail("Cannot verify the local Strata service") from None
    return data["model"]


def _environment(home, timeout):
    provider, alias = LOCAL_MODEL.split("/")
    config = dict(model=LOCAL_MODEL, small_model=LOCAL_MODEL, memory_model=LOCAL_MODEL,
                  enabled_providers=[provider], permission={"*": "deny"}, share="disabled",
                  autoupdate=False, mcp={}, plugin=[], provider={provider: {
                      "npm": "@ai-sdk/openai-compatible", "name": "Local",
                      "options": {"baseURL": local_status.STRATA + "/v1", "timeout": math.ceil(timeout * 1000)},
                      "models": {alias: {"name": alias, "reasoning": True,
                                         "limit": {"context": 262144, "output": 8192},
                                         "modalities": {"input": ["text", "image"], "output": ["text"]}}},
                  }})
    env = {key: value for key, value in os.environ.items() if key.upper() in ("SYSTEMROOT", "WINDIR", "SYSTEMDRIVE")}
    for key in ("HOME", "USERPROFILE", "KILO_TEST_HOME", "OPENCODE_TEST_HOME"):
        env[key] = str(home)
    for key in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_STATE_HOME", "APPDATA",
                "LOCALAPPDATA", "TMP", "TEMP", "TMPDIR"):
        (home / key).mkdir()
        env[key] = str(home / key)
    env.update(KILO_CONFIG_CONTENT=json.dumps(config), KILO_TELEMETRY_LEVEL="off", DO_NOT_TRACK="1",
               KILO_DISABLE_AUTOUPDATE="1", KILO_DISABLE_MODELS_FETCH="1",
               OPENCODE_DISABLE_AUTOUPDATE="1", OPENCODE_DISABLE_MODELS_FETCH="1",
               HTTP_PROXY="http://127.0.0.1:1", HTTPS_PROXY="http://127.0.0.1:1", NO_PROXY="localhost,127.0.0.1")
    return env


def _run(executable, model, args, timeout, prompt=""):
    validate_model(model)
    path = Path(executable)
    if not path.is_absolute() or path.name.lower() not in ("kilo.exe", "kilo") or not path.is_file():
        fail("Specify an absolute path to the Kilo executable")
    try:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            home, cwd = root / "home", root / "empty"
            home.mkdir()
            cwd.mkdir()
            env = _environment(home, timeout)
            _observed(model)
            try:
                result = subprocess.run([str(path), *args], input=prompt, encoding="utf-8", capture_output=True,
                                        cwd=cwd, env=env, timeout=timeout, shell=False)
            finally:
                observed = _observed(model)
    except subprocess.TimeoutExpired:
        raise Fail("Kilo CLI timed out") from None
    except (OSError, ValueError, OverflowError):
        raise Fail("Cannot run the Kilo CLI or read its output") from None
    if result.returncode or result.stderr.strip() or len(result.stdout) > 16 * 1024**2:
        fail("Kilo CLI failed or exceeded its output limit")
    return result.stdout.strip(), observed


def preflight(executable, model):
    version, _ = _run(executable, model, ["--version"], 30)
    if version != "7.8.40":
        fail("Expected Kilo CLI 7.8.40")
    return {"version": version}


def _usage(tokens):
    tokens = tokens if isinstance(tokens, dict) else {}
    cache = tokens.get("cache")
    cache = cache if isinstance(cache, dict) else {}
    visible, reasoning = count(tokens.get("output")), count(tokens.get("reasoning"))
    usage = dict(input=count(tokens.get("input")), cache_read=count(cache.get("read")),
                 cache_write=count(cache.get("write")))
    parts = [*usage.values(), visible, reasoning]
    measured = sum(value for value in parts if value is not None)
    total = count(tokens.get("total"))
    if "total" not in tokens and None not in parts:
        total = count(measured)
    if total is not None and (measured > total or (None not in parts and total != measured)):
        total = None
    output = count(visible + reasoning) if None not in (visible, reasoning) else None
    return dict(tokens=total or None, output=output, reasoning_output=reasoning, **usage)


def _response(output):
    started, finished = False, False
    answer = []
    for line in output.split("\n"):
        try:
            event = json.loads(line, object_pairs_hook=unique)
        except (ValueError, RecursionError):
            raise Fail("Kilo CLI returned invalid JSON") from None
        if not isinstance(event, dict) or not isinstance(event.get("part"), dict) or event.get("error"):
            fail("Kilo CLI returned an error or invalid event")
        part = event["part"]
        kind = event.get("type")
        if finished or not isinstance(kind, str) or part.get("type") != kind.replace("_", "-"):
            fail("Unexpected Kilo CLI event")
        if kind == "step_start" and not started:
            started = True
        elif started and kind == "text" and isinstance(part.get("text"), str):
            answer.append(part["text"])
        elif started and kind == "step_finish" and part.get("reason") == "stop":
            usage = _usage(part.get("tokens"))
            finished = True
        else:
            fail("Kilo CLI returned a tool request or unexpected event")
    text = "".join(answer)
    if not finished or not text.strip() or re.search(r"[\0\ud800-\udfff]", text):
        fail("Kilo CLI returned an incomplete or invalid answer")
    return dict(answer=text, **usage)


def invoke(executable, model, effort, prompt, timeout):
    if effort is not None:
        fail("Kilo local benchmarks require an unset effort")
    if type(timeout) not in (int, float) or not math.isfinite(timeout) or timeout <= 0:
        fail("Expected a positive timeout in seconds")
    validate_prompt(prompt)
    args = ["run", "--pure", "--format", "json", "--model", LOCAL_MODEL, "--title", "Local benchmark"]
    output, observed = _run(executable, model, args, timeout, prompt)
    return dict(model=observed, effort=None, **_response(output))


def selftest():
    from tools.benchmark_kilo_test import selftest as run
    run()
