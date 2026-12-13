import argparse
import json
import os
import re
import secrets
import sqlite3
import tempfile
from contextlib import closing, contextmanager
from pathlib import Path

from tools._lib import MODEL_TIERS, Fail, fail, main, milestone_logs, model_request, profile_in_use, profile_project
from tools.provider import PROVIDERS, SUBAGENT_STOP, binding_errors
from tools.providers.kilo import LOCAL_MODEL

LIMITS = {"claude": 4, "codex": 3, "antigravity": 3, "kilo": 1}
PROFILES = {
    "economy": "Run one worker at a time. Skip optional work.",
    "balanced": "Use workers for independent tasks that justify a separate context.",
    "fast": "Start independent tasks together up to the limit.",
    "quality": "Ask a second worker to check high-risk findings independently.",
    "local": "Run in sequence in the verified local Kilo session.",
}
ROLES = {"explore": "setup-explorer", "docs": "setup-explorer", "failure": "setup-explorer", "review": "review-worker", "test-gaps": "review-worker"}
REPLY_KEYS = {"id", "status", "summary", "findings"}
INVOCATION = re.compile("[0-9a-f]{32}")


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        fail("duplicate JSON field")
    return result


def route(provider=None, profile=None, agent="worker", tier="light", *, project=None, environment=None):
    environment = os.environ if environment is None else environment
    provider = provider or environment.get("SETUP_PROVIDER")
    if provider not in PROVIDERS:
        fail(f"Choose --provider or SETUP_PROVIDER from {', '.join(PROVIDERS)}")
    if tier not in MODEL_TIERS or not re.fullmatch(r"[a-z][a-z0-9_-]{0,63}", agent):
        fail("Invalid agent name or tier")
    if project is None:
        project = profile_project(strict=True)
    models = project.get("models", {})
    if not isinstance(models, dict):
        fail("tools/project.toml requires a table for models")
    if provider in models:
        errors = binding_errors({**project, "models": {provider: models[provider]}})
        if errors:
            fail("\n".join(errors))
    binding, table = profile_in_use(project, provider)
    model, effort = model_request(table, provider, agent, tier)
    local = provider == "kilo" and model == LOCAL_MODEL
    profile = profile or environment.get("SETUP_PROFILE") or ("local" if local else "balanced")
    if profile not in PROFILES or local != (profile == "local"):
        fail("The local profile requires Kilo with the Strata binding. Other sessions use economy, balanced, fast or quality.")
    selected = {
        "provider": provider,
        "profile": profile,
        "binding_profile": binding,
        "agent": agent,
        "tier": tier,
        "model": model or "inherit",
        "effort": effort,
        "native": not local,
        "limit": 1 if profile == "economy" else LIMITS[provider],
        "stop_hook": provider in SUBAGENT_STOP,
        "strategy": PROFILES[profile],
    }
    if not local and selected["model"] == "inherit":
        selected["warning"] = "The session supplies the model. Its cost is unknown."
    return selected


@contextmanager
def request_store(logs):
    logs.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(logs / "agent-requests.sqlite3")) as database:
        with database:
            database.execute("BEGIN IMMEDIATE")
            database.execute("CREATE TABLE IF NOT EXISTS requests (id TEXT PRIMARY KEY, metadata TEXT)")
            yield database


def request(selected, logs=None):
    invocation = secrets.token_hex(16)
    result = {**selected, "invocation": invocation, "marker": "setup-request=" + invocation}
    try:
        with request_store(logs or milestone_logs()) as database:
            metadata = {key: selected[key] for key in ("provider", "profile", "binding_profile", "agent", "tier", "model", "effort")}
            database.execute("INSERT INTO requests VALUES (?, ?)", (invocation, json.dumps(metadata)))
    except (OSError, sqlite3.Error):
        result["telemetry"] = "unavailable"
    return result


def selftest():
    project = {
        "models": {
            "claude": {"light": "haiku", "standard": "sonnet", "deep": "opus"},
            "codex": {"profile": "bound"},
            "antigravity": {"light": "flash", "standard": "pro", "deep": "pro"},
        },
        "profiles": {"bound": {"codex": {"light": {"model": "gpt-6-luna", "effort": "high"}, "standard": "base", "deep": "full", "reviewer": {"deep": "review"}}}},
    }

    def choose(*args, **kwargs):
        return route(*args, project=project, environment={}, **kwargs)

    def rejected(*args, **kwargs):
        try:
            choose(*args, **kwargs)
        except Fail:
            return True
        return False

    codex = choose("codex")
    kilo = choose("kilo")
    env = {"SETUP_PROVIDER": "claude", "SETUP_PROFILE": "fast"}
    cases = {
        "missing provider": rejected(),
        "unknown provider": rejected("another"),
        "unknown profile": rejected("codex", "another"),
        "no local cloud": rejected("claude", "local") and rejected("kilo", "local"),
        "session": route(project=project, environment=env)["model"] == "haiku",
        "per-agent binding": choose("codex", "quality", "reviewer", "deep")["model"] == "review",
        "explicit binding": (codex["model"], codex["effort"], codex["limit"]) == ("gpt-6-luna", "high", 3),
        "class": (choose("antigravity")["model"], choose("antigravity")["limit"]) == ("flash", 3),
        "sequential": (kilo["profile"], kilo["model"], kilo["limit"], kilo["native"]) == ("balanced", "inherit", 1, True),
        "economy": choose("claude", "economy")["limit"] == 1 and choose("claude", "fast")["limit"] == 4,
        "unbound": route("codex", project={}, environment={})["model"] == "inherit",
    }
    project["models"]["kilo"] = {tier: "remote/model" for tier in MODEL_TIERS}
    cases["no local override"] = rejected("kilo", "local") and choose("codex") == codex
    remote = choose("kilo")
    cases["explicit Kilo binding"] = remote["profile"] == "balanced" and remote["model"] == "remote/model" and remote["limit"] == 1
    project["models"]["kilo"]["reviewer"] = {"light": LOCAL_MODEL}
    cases["no mixed Kilo"] = rejected("kilo")
    project["models"]["kilo"] = {tier: LOCAL_MODEL for tier in MODEL_TIERS}
    pinned = choose("kilo")
    cases["local alias"] = pinned["model"] == LOCAL_MODEL and pinned["profile"] == "local" and not pinned["native"] and rejected("kilo", "fast")
    project["models"]["kilo"]["light"] = "inherit"
    cases["single Kilo model"] = rejected("kilo")
    project["models"]["kilo"] = {tier: "inherit" for tier in MODEL_TIERS}
    cases["explicit inheritance"] = choose("kilo")["profile"] == "balanced" and rejected("kilo", "local")
    with tempfile.TemporaryDirectory() as folder:
        first = request(codex, Path(folder))
        second = request(codex, Path(folder))
        cases["distinct requests"] = first["marker"] != second["marker"] and "telemetry" not in first
    errors = [name for name, result in cases.items() if not result]
    if errors:
        fail(f"routing selftest failed: {', '.join(errors)}")
    print(f"routing selftest passed: {len(cases)} checks")


def run(args):
    if args == ["selftest"]:
        return selftest()
    parser = argparse.ArgumentParser(prog="python -m tools.routing")
    parser.add_argument("command", choices=["show", "request"])
    parser.add_argument("--provider", choices=PROVIDERS)
    parser.add_argument("--profile", choices=PROFILES)
    parser.add_argument("--agent", default="worker")
    parser.add_argument("--tier", choices=MODEL_TIERS, default="light")
    options = parser.parse_args(args)
    selected = route(options.provider, options.profile, options.agent, options.tier)
    print(json.dumps(request(selected) if options.command == "request" else selected))


if __name__ == "__main__":
    main(run)
