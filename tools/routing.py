import argparse
import json
import os
import re
import secrets
import shutil
import sqlite3
import tempfile
from contextlib import closing, contextmanager
from pathlib import Path

from tools._lib import MODEL_TIERS, ROOT, Fail, fail, main, milestone_logs, model_request, profile_in_use, profile_project
from tools.provider import PROVIDERS, SUBAGENT_STOP, binding_errors, model_of
from tools.providers.kilo import LOCAL_MODEL
from tools.setup import PROGRAMS

LIMITS = {"claude": 4, "codex": 3, "antigravity": 3, "kilo": 1}
PROFILES = {
    "economy": "Run one worker at a time. Skip optional work.",
    "balanced": "Use workers for independent tasks that justify a separate context.",
    "fast": "Start independent tasks together up to the limit.",
    "quality": "Ask a second worker to check high-risk findings independently.",
    "local": "Run in sequence in the verified local Kilo session.",
}
ROLES = {
    **dict.fromkeys(("explore", "docs", "failure", "callers", "dependencies", "conventions"), "setup-explorer"),
    **dict.fromkeys(("review", "test-gaps", "correctness", "architecture", "regression", "security"), "review-worker"),
}
REPLY_KEYS = {"id", "status", "summary", "findings"}
INVOCATION = re.compile("[0-9a-f]{32}")
TASKS = {"lookup": "light", "implementation": "standard", "architecture": "deep", "review": "deep", "security": "deep"}
ESCALATIONS = {
    "missing-evidence": "Collect the missing inputs before making another request.",
    "failed-verification": "Trace the failure to its cause and verify the fix.",
    "conflicting-evidence": "Have a full specialist check each disputed input against the original source.",
    "expanded-scope": "Confirm the new scope and its required checks before continuing.",
}


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        fail("duplicate JSON field")
    return result


def route(provider=None, profile=None, agent="worker", tier="light", *, project=None, environment=None,
          task=None, escalate=(), free_slots=None, no_native=False):
    environment = os.environ if environment is None else environment
    session = environment.get("SETUP_PROVIDER")
    provider = provider or session
    if provider not in PROVIDERS:
        fail(f"Choose --provider or SETUP_PROVIDER from {', '.join(PROVIDERS)}")
    if session and session != provider:
        fail("The provider differs from SETUP_PROVIDER. Check the current session.")
    if tier not in MODEL_TIERS or not re.fullmatch(r"[a-z][a-z0-9_-]{0,63}", agent):
        fail("Invalid agent name or tier")
    if free_slots is not None and (type(free_slots) is not int or free_slots < 0):
        fail("Supply a nonnegative number of free slots")
    if (task is not None and task not in TASKS) or set(escalate) - ESCALATIONS.keys():
        fail("Invalid task or escalation")
    required = {"implementation": "implementor", "review": "reviewer", "security": "reviewer"}.get(task)
    if required:
        if agent not in ("worker", required):
            fail(f"Use the full {required} for {task}")
        agent = required
    tier = max(tier, TASKS.get(task, "light"), key=MODEL_TIERS.index)
    excerpt = agent in ROLES.values()
    if excerpt and tier != "light":
        fail("Excerpt workers run on light. Select the responsible full agent.")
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
    local = provider == "kilo" and model_of(table.get("light")) == LOCAL_MODEL
    session_profile = environment.get("SETUP_PROFILE")
    profile = profile or session_profile or ("local" if local else "balanced")
    if profile not in PROFILES or local != (profile == "local") or (session_profile == "local" and not local):
        fail("The local profile requires Kilo with the Strata binding. Other sessions use economy, balanced, fast or quality.")
    actions = [text for reason, text in ESCALATIONS.items() if reason in escalate]
    blocked = ""
    if "missing-evidence" in escalate:
        blocked = ESCALATIONS["missing-evidence"]
    elif excerpt and escalate:
        blocked = "Escalate to the responsible full agent with the original inputs."
    elif escalate and not local and tier != "deep":
        tier = MODEL_TIERS[MODEL_TIERS.index(tier) + 1]
    model, effort = model_request(table, provider, agent, tier)
    native = not local and not no_native and free_slots != 0
    limit = LIMITS[provider] if native and profile != "economy" else 1
    strategy = PROFILES[profile]
    if local and (tier != "light" or escalate):
        strategy += " Split the task into smaller parts. Check each result in a fresh context with the same model."
    elif not native and not local:
        strategy = "Process excerpts in sequence in this session. Keep mandatory full checks independent."
        if not blocked and not excerpt and agent != "worker":
            blocked = "Wait for an independent context for the full agent."
    selected = {
        "provider": provider,
        "profile": profile,
        "binding_profile": binding,
        "agent": agent,
        "tier": tier,
        "model": model or "inherit",
        "effort": effort,
        "native": native,
        "limit": min(limit, free_slots) if native and free_slots is not None else limit,
        "stop_hook": native and provider in SUBAGENT_STOP,
        "strategy": strategy,
    }
    if task:
        selected["task"] = task
    if actions:
        selected["actions"] = actions
    if blocked:
        selected["blocked"] = blocked
    if not local and selected["model"] == "inherit":
        selected["warning"] = "The session supplies the model. Its cost is unknown."
    return selected


def capabilities(selected, free_slots=None, no_native=False):
    provider = selected["provider"]
    hooks = {
        "claude": ".claude/settings.json",
        "codex": ".codex/hooks.json",
        "antigravity": ".agents/hooks.json",
        "kilo": ".kilo/plugin/setup-hooks.ts",
    }[provider]
    agents = ROOT / Path(hooks).parts[0] / "agents"
    extension = ".toml" if provider == "codex" else ".md"
    evidence = {
        "cli_on_path": bool(shutil.which(PROGRAMS[provider])),
        "hooks_file_present": (ROOT / hooks).is_file(),
        "agent_files": sorted(path.stem for path in agents.glob("*" + extension) if path.is_file()),
    }
    client = {
        "native": False if no_native else None,
        "free_slots": free_slots,
        "verify": [
            "Check the active client, including extensions without a CLI.",
            "Confirm available roles, model choices, effort, hooks, tool permissions and free slots.",
            "Use native excerpt workers only when the client enforces tool restrictions.",
        ],
    }
    if provider == "antigravity":
        client["planner"] = "Check Neon or Carbon in the client. Avoid a second planning pass."
        client["executor"] = "Check Hydrogen in the client."
        client["agent_class"] = selected["model"]
    elif provider == "codex":
        client["verify"].append("Check /status and /hooks in a trusted session. Start agents in fresh contexts.")
    elif provider == "claude":
        client["verify"].append("Check model and effort overrides in the active session.")
    elif selected["profile"] == "local":
        client["verify"].append("Run python -m tools.local_status strata first. Verify the loaded model. Stop if either check fails.")
    return {"policy": selected, "local_evidence": evidence, "client": client}


@contextmanager
def request_store(logs):
    logs.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(logs / "agent-requests.sqlite3")) as database:
        with database:
            database.execute("BEGIN IMMEDIATE")
            database.execute("CREATE TABLE IF NOT EXISTS requests (id TEXT PRIMARY KEY, metadata TEXT)")
            yield database


def request(selected, logs=None):
    if selected.get("blocked"):
        fail(selected["blocked"])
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
        return route(*args, project=project, environment=kwargs.pop("environment", {}), **kwargs)

    def rejected(*args, **kwargs):
        try:
            choose(*args, **kwargs)
        except Fail:
            return True
        return False

    codex = choose("codex")
    kilo = choose("kilo")
    env = {"SETUP_PROVIDER": "claude", "SETUP_PROFILE": "fast"}
    security = choose("codex", "economy", task="security")
    expanded = choose("codex", task="implementation", escalate=["expanded-scope"])
    mixed = ["failed-verification", "conflicting-evidence"]
    conflict = choose("codex", escalate=mixed)
    missing = choose("codex", escalate=[*mixed, "missing-evidence"])
    serial = choose("codex", "fast", "setup-explorer", free_slots=0)
    disabled = choose("claude", "fast", "review-worker", no_native=True, free_slots=4)
    gravity = capabilities(choose("antigravity", task="architecture"))
    cases = {
        "missing provider": rejected(),
        "unknown provider": rejected("another"),
        "unknown profile": rejected("codex", "another"),
        "no local cloud": rejected("claude", "local") and rejected("kilo", "local"),
        "session": route(project=project, environment=env)["model"] == "haiku",
        "provider mismatch": rejected("codex", environment=env),
        "local session": rejected("claude", "fast", environment={"SETUP_PROFILE": "local"}),
        "per-agent binding": choose("codex", "quality", "reviewer", "deep")["model"] == "review",
        "explicit binding": (codex["model"], codex["effort"], codex["limit"]) == ("gpt-6-luna", "high", 3),
        "class": (choose("antigravity")["model"], choose("antigravity")["limit"]) == ("flash", 3),
        "sequential": (kilo["profile"], kilo["model"], kilo["limit"], kilo["native"]) == ("balanced", "inherit", 1, True),
        "economy": choose("claude", "economy")["limit"] == 1 and choose("claude", "fast")["limit"] == 4,
        "unbound": route("codex", project={}, environment={})["model"] == "inherit",
        "lookup": choose("claude", "quality", task="lookup")["model"] == "haiku",
        "printed minimum": choose("codex", "economy", "implementor", "deep", task="lookup")["model"] == "full",
        "bounded": choose("codex", task="implementation")["model"] == "base",
        "first review": choose("codex", task="review")["model"] == "review",
        "later review": choose("claude", "fast", "reviewer", "light")["model"] == "haiku",
        "security": (security["agent"], security["model"], security["effort"]) == ("reviewer", "review", "high"),
        "full specialist": rejected("codex", agent="review-worker", task="security") and rejected("codex", agent="reviewer", task="implementation"),
        "fixed worker tier": rejected("codex", agent="setup-explorer", tier="standard"),
        "worker handoff": choose("codex", agent="review-worker", escalate=mixed).get("blocked"),
        "expansion": (expanded["model"], expanded["effort"]) == ("full", "high"),
        "one escalation": conflict["model"] == "base" and len(conflict["actions"]) == 2 and conflict == choose("codex", escalate=mixed[::-1] + mixed),
        "deep ceiling": choose("claude", tier="deep", escalate=mixed)["model"] == "opus",
        "prerequisite": missing["model"] == codex["model"] and missing["blocked"] == missing["actions"][0],
        "valid inputs": rejected("codex", free_slots=-1) and rejected("codex", task="invalid") and rejected("codex", escalate=["invalid"]),
        "capacity": choose("claude", "fast", free_slots=2)["limit"] == 2 and choose("codex", "fast", free_slots=10)["limit"] == 3,
        "serial excerpts": all(item["limit"] == 1 and not item["native"] and not item["stop_hook"] for item in (serial, disabled)),
        "independent review": choose("codex", task="review", free_slots=0).get("blocked"),
        "client facts": gravity["client"]["native"] is None and gravity["client"]["free_slots"] is None,
        "agent class": gravity["client"]["agent_class"] == "pro" and "planner" in gravity["client"] and "executor" in gravity["client"],
    }
    for name in PROVIDERS:
        evidence = capabilities(choose(name))["local_evidence"]
        cases[name + " files"] = "reviewer" in evidence["agent_files"] and evidence["hooks_file_present"]
    project["models"]["kilo"] = {tier: "remote/model" for tier in MODEL_TIERS}
    cases["no local override"] = rejected("kilo", "local") and choose("codex") == codex
    remote = choose("kilo")
    cases["explicit Kilo binding"] = remote["profile"] == "balanced" and remote["model"] == "remote/model" and remote["limit"] == 1
    project["models"]["kilo"]["reviewer"] = {"light": LOCAL_MODEL}
    cases["no mixed Kilo"] = rejected("kilo")
    project["models"]["kilo"] = {tier: LOCAL_MODEL for tier in MODEL_TIERS}
    pinned = choose("kilo")
    cases["local alias"] = pinned["model"] == LOCAL_MODEL and pinned["profile"] == "local" and not pinned["native"] and rejected("kilo", "fast")
    difficult = choose("kilo", task="implementation", escalate=mixed, free_slots=8)
    cases["local escalation"] = difficult["model"] == LOCAL_MODEL and difficult["limit"] == 1 and "fresh context" in difficult["strategy"] and not difficult["native"]
    project["models"]["kilo"]["light"] = "inherit"
    cases["single Kilo model"] = rejected("kilo")
    project["models"]["kilo"] = {tier: "inherit" for tier in MODEL_TIERS}
    cases["explicit inheritance"] = choose("kilo")["profile"] == "balanced" and rejected("kilo", "local")
    with tempfile.TemporaryDirectory() as folder:
        try:
            request(missing, Path(folder))
            cases["blocked request"] = False
        except Fail:
            cases["blocked request"] = not list(Path(folder).iterdir())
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
    parser.add_argument("command", choices=["show", "request", "capabilities"])
    parser.add_argument("--provider", choices=PROVIDERS)
    parser.add_argument("--profile", choices=PROFILES)
    parser.add_argument("--agent", default="worker")
    parser.add_argument("--tier", choices=MODEL_TIERS, default="light", help="minimum tier from the skill or printed instruction")
    parser.add_argument("--task", choices=TASKS)
    parser.add_argument("--escalate", choices=ESCALATIONS, action="append", default=[])
    parser.add_argument("--free-slots", type=int, help="available native slots after reservations")
    parser.add_argument("--no-native", action="store_true", help="disable native delegation for this command")
    options = parser.parse_args(args)
    selected = route(options.provider, options.profile, options.agent, options.tier, task=options.task,
                     escalate=options.escalate, free_slots=options.free_slots, no_native=options.no_native)
    if options.command == "capabilities":
        selected = capabilities(selected, options.free_slots, options.no_native)
    elif options.command == "request":
        selected = request(selected)
    print(json.dumps(selected))


if __name__ == "__main__":
    main(run)
