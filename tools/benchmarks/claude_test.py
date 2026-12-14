import json
import os
import subprocess
import tempfile
from pathlib import Path
from unittest.mock import patch

from tools._lib import Fail, fail
from tools.benchmarks.claude import invoke, preflight


def selftest():
    cases = {}
    login = dict(loggedIn=True, authMethod="claude.ai", apiProvider="firstParty", subscriptionType="max",
                 apiKeySource=None, email="private")
    model = "claude-haiku-5-5"
    init = dict(type="system", subtype="init", apiKeySource="none", tools=[], mcp_servers=[], model=model,
                plugins=[{"path": "builtin"}], per_turn_effort_active=True)
    message = dict(role="assistant", model=model, content=[{"type": "text", "text": "yes"}])
    windows = dict(five_hour=dict(utilization=0.25, resetsAt=1800000000, detail="private"),
                   seven_day=dict(utilization=0.11, resetsAt=1800400000), other="private")
    rate = dict(status="allowed", isUsingOverage=False, unifiedWindows=windows)
    usage = dict(input_tokens=42, output_tokens=13, cache_read_input_tokens=20, cache_creation_input_tokens=7,
                 cache_creation=dict(ephemeral_1h_input_tokens=5, ephemeral_5m_input_tokens=2), detail="private")
    provider = dict(provider="firstParty", canonicalModel=model, costBasis="list", costUSD=0.0001252)
    result = dict(type="result", subtype="success", is_error=False, result="yes", usage=usage, permission_denials=[],
                  modelUsage={model: provider}, total_cost_usd=1.5)
    prompt = "Read this plain excerpt.\n'private' \u00fc"
    calls = []

    def events(start=init, reply=message, limit=rate, final=result):
        records = [{"type": "system", "subtype": "ui_invalidate"}, start,
                   {"type": "system", "subtype": "thinking_tokens", "estimated_tokens": 9, "estimated_tokens_delta": 2},
                   {"type": "assistant", "message": dict(message, content=[{"type": "thinking"}])},
                   {"type": "assistant", "message": reply}]
        if limit is not None:
            records.append({"type": "rate_limit_event", "rate_limit_info": limit})
        records.append(final)
        return "\n".join(map(json.dumps, records))

    def command(args, *, input, cwd, env, **options):
        if not Path(cwd).is_dir() or list(Path(cwd).iterdir()):
            fail("Claude must start in an empty directory")
        calls.append((args, input, cwd, env))
        if args[1:] == ["--version"]:
            return subprocess.CompletedProcess(args, 0, "2.1.346 (Claude Code)\n", "")
        if args[-3:] == ["auth", "status", "--json"]:
            return subprocess.CompletedProcess(args, 0, json.dumps(status), "")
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

    with tempfile.TemporaryDirectory() as folder, patch("subprocess.run", side_effect=command), \
            patch.dict(os.environ, {"TEMP": folder, "SECRET": "private"}, clear=True):
        exe = Path(folder) / "claude.exe"
        exe.touch()
        status, output, code, error = login, events(), 0, ""
        info = preflight(exe)
        cases["subscription"] = info == dict(version="2.1.346", authMethod="claude.ai", apiProvider="firstParty", subscription="max")
        request = (exe, "haiku", "default", prompt, 120)
        answer = invoke(*request)
        args, data, cwd, child = calls[-1]
        cases["usage and uncertainty"] = answer == dict(
            model=model, effort=None, answer="yes", tokens=82, input=42, output=13, cache_read=20, cache_write=7,
            cache_write_1h=5, cache_write_5m=2, list_usd=0.0001252,
            allowance=dict(five_hour=dict(used_pct=25, reset=1800000000), seven_day=dict(used_pct=11, reset=1800400000)))
        cases["stdin"] = data == prompt and all("private" not in arg for arg in args)
        cases["isolated"] = (not Path(cwd).exists() and args[0] == str(exe) and "--effort" not in args and
                             args[args.index("--tools") + 1] == args[args.index("--setting-sources") + 1] == "" and
                             json.loads(args[args.index("--settings") + 1])["disableAllHooks"] and
                             {"--no-session-persistence", "--strict-mcp-config", "--no-chrome", "--disable-slash-commands", "-p"} <= set(args)
                             and "SECRET" not in child and child["DISABLE_AUTOUPDATER"] == "1")
        output = events(reply=dict(message, effort="medium"), limit=dict(rate, unifiedWindows=None),
                        final=dict(result, usage=dict(usage, output_tokens=False, cache_creation="private"),
                                   modelUsage={model: dict(provider, costBasis="unknown")}))
        answer = invoke(exe, "haiku", "medium", prompt, 120)
        cases["observed effort"] = answer["effort"] == "medium" and answer["tokens"] is None and "--effort" in calls[-1][0]
        cases["unknown fields"] = (answer["output"] is answer["cache_write_1h"] is answer["cache_write_5m"] is answer["list_usd"] is None
                                   and answer["input"] == 42 and answer["allowance"] == dict(five_hour=None, seven_day=None))
        cases["fresh directory"] = len(set(call[2] for call in calls)) == len(calls)
        rejected("wrong effort", invoke, exe, "haiku", "high", prompt, 120)
        for index, value in enumerate((True, -1, "private", float("nan"), float("inf"), 2**63, None)):
            limits = dict(five_hour=dict(utilization=value, resetsAt=1800000000), seven_day=dict(utilization=0.5, resetsAt=value))
            output = events(limit=dict(rate, unifiedWindows=limits), final=dict(result, modelUsage={model: dict(provider, costUSD=value)}))
            answer = invoke(*request)
            cases[f"invalid measurements {index}"] = answer["list_usd"] is None and answer["allowance"] == dict(five_hour=None, seven_day=None)
        limits = dict(five_hour=dict(utilization=0, resetsAt=1800000000), seven_day=dict(utilization=1.01, resetsAt=1800400000))
        output = events(limit=dict(rate, unifiedWindows=limits), final=dict(result, modelUsage={model: dict(provider, costUSD=0)}))
        answer = invoke(*request)
        cases["zero observations"] = (answer["list_usd"] == 0 and answer["allowance"] ==
                                      dict(five_hour=dict(used_pct=0, reset=1800000000), seven_day=None))
        for key, value in (("loggedIn", False), ("apiProvider", "bedrock"), ("authMethod", "api_key"),
                           ("subscriptionType", "pro"), ("apiKeySource", "env")):
            status = dict(login, **{key: value})
            rejected(key, invoke, *request)
            cases[key] &= not calls[-1][1]
        status = login
        before = len(calls)
        for key in ("ANTHROPIC_API_KEY", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_EFFORT_LEVEL", "CLAUDE_CONFIG_DIR"):
            with patch.dict(os.environ, {key: "private"}):
                rejected(key, preflight, exe)
        rejected("command", invoke, exe, "haiku", None, "/resume", 120)
        rejected("local reference", invoke, exe, "haiku", None, "Read @private", 120)
        cases["refused before launch"] = len(calls) == before
        for name, output in {
            "API key": events(start=dict(init, apiKeySource="ANTHROPIC_API_KEY")),
            "plugin": events(start=dict(init, plugins=[{"path": "private"}])),
            "MCP": events(start=dict(init, mcp_servers=[{}])),
            "tool enabled": events(start=dict(init, tools=["Read"])),
            "tool called": events(reply=dict(message, content=[{"type": "tool_use"}])),
            "tool stop": events(reply=dict(message, stop_reason="tool_use")),
            "server tool": events(final=dict(result, usage=dict(usage, server_tool_use={"web_search_requests": 1}))),
            "wrong model": events(reply=dict(message, model="claude-opus-5-5")),
            "wrong provider": events(final=dict(result, modelUsage={model: dict(provider, provider="vertex")})),
            "denied": events(final=dict(result, permission_denials=[{}])),
            "rate missing": events(limit=None),
            "rate rejected": events(limit=dict(rate, status="rejected")),
            "overage": events(limit=dict(rate, isUsingOverage=True)),
            "billing": events(final=dict(result, is_error=True, result="billing private")),
            "no result": events().rsplit("\n", 1)[0],
            "malformed": "private",
            "duplicate key": '{"type":"private","type":"system"}',
            "timeout": subprocess.TimeoutExpired(["private"], 120),
            "OS error": OSError("private"),
        }.items():
            rejected(name, invoke, *request)
        code, error, output = 1, "too many requests private", ""
        rejected("CLI failure", invoke, *request)
    failures = [name for name, passed in cases.items() if not passed]
    if failures:
        fail("Claude benchmark selftest failed on " + ", ".join(failures))
    print(f"Claude benchmark selftest passed {len(cases)} checks")


if __name__ == "__main__":
    selftest()
