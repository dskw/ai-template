import argparse
import json
import os
import re
import secrets
import shutil
import sqlite3
import tempfile
import time
from contextlib import closing, contextmanager
from pathlib import Path

from tools._lib import MODEL_TIERS, ROOT, Fail, fail, main, milestone_logs, model_request, profile_in_use, profile_project
from tools.provider import PROVIDERS, SUBAGENT_STOP, binding_errors
from tools.providers import pi
from tools.setup import PROGRAMS

STRATA = pi.LOCAL_ENDPOINT
PI_PROVIDER, PI_MODEL = pi.LOCAL_MODEL.split("/")
PI_CONTEXT = pi.LOCAL_CONTEXT
LIMITS = {"claude": 4, "codex": 3, "antigravity": 3, "pi": 1}
# the agent layers that a provider runs below the main session: a lead and its agents need two
DEPTH = {"claude": 3, "codex": 2, "antigravity": 3, "pi": 0}
LEAD = "lead"
NO_TEAM = "This session runs no lead team. Run the work in one session per worktree."
PROFILES = {
    "economy": "Run one worker at a time. Skip optional work.",
    "balanced": "Use workers for independent tasks that justify a separate context.",
    "fast": "Start independent tasks together up to the limit.",
    "quality": "Ask a second worker to check high-risk findings independently.",
    "local": "Run in sequence in the verified local Strata session.",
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


def known_roles():
    """The roles of a request: the worker, the roles of the template and each agent definition of the project."""
    return {"worker", "implementor", "reviewer", "researcher", LEAD, *ROLES.values(), *(path.stem for path in (ROOT / ".agents" / "source" / "agents").glob("*.md"))}


def teams(provider, project):
    """Whether the main session orchestrates lead teams: the provider runs two agent layers and the project keeps
    `teams` on."""
    return DEPTH[provider] >= 2 and project.get("teams", "on") != "off"


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        fail("duplicate JSON field")
    return result


def pi_profile(environment):
    directory = Path(environment.get("PI_CODING_AGENT_DIR", ""))
    if not directory.is_absolute() or directory.as_posix().startswith("//"):
        fail("Start Pi with the portable launcher to set PI_CODING_AGENT_DIR.")
    path = directory / "models.json"
    try:
        if not path.is_file() or path.stat().st_size > 1024 * 1024:
            fail("Pi models.json missing or too large")
        config = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)
        provider = config["providers"][PI_PROVIDER]
        model, = provider["models"]
        if (set(config) == {"providers"} and set(config["providers"]) == {PI_PROVIDER}
                and set(provider) <= {"baseUrl", "api", "apiKey", "models", "compat"}
                and provider["baseUrl"] == STRATA + "/v1" and provider["api"] == "openai-completions"
                and provider["apiKey"] == "local" and isinstance(provider["models"], list)
                and set(model) <= {"id", "name", "reasoning", "input", "contextWindow", "maxTokens"}
                and model["id"] == PI_MODEL and model["contextWindow"] == PI_CONTEXT):
            return
    except (OSError, KeyError, TypeError, ValueError, RecursionError):
        pass
    fail("Check the portable Pi models.json for the single local Strata model and endpoint.")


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
    if agent not in known_roles():
        fail(f"Unknown agent {agent}. Use worker or a definition of .agents/source/agents")
    if free_slots is not None and (type(free_slots) is not int or free_slots < 0):
        fail("Supply a nonnegative number of free slots")
    if (task is not None and task not in TASKS) or set(escalate) - ESCALATIONS.keys():
        fail("Invalid task or escalation")
    required = {"implementation": "implementor", "review": "reviewer", "security": "reviewer"}.get(task)
    if required:
        if agent not in ("worker", required):
            fail(f"Use the full {required} for {task}")
        agent = required
    tier = max(tier, TASKS.get(task, "light"), "standard" if agent == LEAD else "light", key=MODEL_TIERS.index)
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
    local = provider == "pi"
    session_profile = environment.get("SETUP_PROFILE")
    if local and session_profile not in (None, "local"):
        fail("Pi requires the local profile for the whole session.")
    profile = profile or session_profile or ("local" if local else "balanced")
    if profile not in PROFILES or local != (profile == "local") or (session_profile == "local" and not local):
        fail("The local profile requires portable Pi. Other sessions use economy, balanced, fast or quality.")
    actions = [text for reason, text in ESCALATIONS.items() if reason in escalate]
    blocked = ""
    if "missing-evidence" in escalate:
        blocked = ESCALATIONS["missing-evidence"]
    elif excerpt and escalate:
        blocked = "Escalate to the responsible full agent with the original inputs."
    elif escalate and not local and tier != "deep":
        tier = MODEL_TIERS[MODEL_TIERS.index(tier) + 1]
    if local:
        model, effort = pi.LOCAL_MODEL, ""
        if session:
            pi_profile(environment)
        elif not blocked:
            blocked = "Start the portable Pi launcher with SETUP_PROVIDER=pi before requesting work."
    else:
        model, effort = model_request(table, provider, agent, tier)
    native = not no_native and free_slots != 0
    if agent == LEAD and not blocked and not (native and teams(provider, project)):
        blocked = NO_TEAM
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
        "depth": DEPTH[provider] if native else 0,
        "teams": native and teams(provider, project),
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
        "pi": pi.EXTENSION,
    }[provider]
    if provider == "pi":
        folder = ROOT / ".agents" / "source" / "agents"
        extension = ".md"
    else:
        folder = ROOT / Path(hooks).parts[0] / "agents"
        extension = ".toml" if provider == "codex" else ".md"
    evidence = {
        "cli_on_path": bool(shutil.which(PROGRAMS[provider])),
        "hooks_file_present": (ROOT / hooks).is_file(),
        "agent_files": sorted(path.stem for path in folder.glob("*" + extension) if path.is_file()),
    }
    client = {
        "native": False if no_native else None,
        "free_slots": 1 if provider == "pi" else free_slots,
        "verify": [
            "Check the active client, including extensions without a CLI.",
            "Confirm available roles, model choices, effort, hooks, tool permissions and free slots.",
            "Confirm that an agent can start agents before the first lead. The depth names the layers below the main session.",
            "Use native excerpt workers only when the client enforces tool restrictions.",
        ],
    }
    if provider == "antigravity":
        client["planner"] = "Check Neon or Carbon in the client. Avoid a second planning pass."
        client["executor"] = "Check Hydrogen in the client."
        client["agent_class"] = selected["model"]
    elif provider == "codex":
        client["verify"].append("Codex lacks hook prompts. Verify the chat decision guard, agent transcripts for waits and complete audit output. Use manual records when output is missing.")
        client["verify"].append("Check /status and /hooks in a trusted session. Start agents in fresh contexts.")
    elif provider == "claude":
        client["verify"].append("Check native permission prompts and Read hooks. Require a separate chat decision even when prompts are disabled.")
        client["verify"].append("Check model and effort overrides in the active session.")
    elif provider == "pi":
        client["verify"] = ["Check the portable Pi launcher, the trusted project extension and the runtime extensions agent, AskUserQuestion and web."]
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


def request(selected, logs=None, extra=None):
    if selected.get("blocked"):
        fail(selected["blocked"])
    invocation = secrets.token_hex(16)
    result = {**selected, **(extra or {}), "invocation": invocation, "marker": "setup-request=" + invocation}
    try:
        with request_store(logs or milestone_logs()) as database:
            metadata = {key: selected[key] for key in ("provider", "profile", "binding_profile", "agent", "tier", "model", "effort")}
            metadata["worktree"] = str(ROOT.resolve())
            metadata.update(extra or {})
            metadata['requested_ms'] = time.time_ns() // 1_000_000
            database.execute("INSERT INTO requests VALUES (?, ?)", (invocation, json.dumps(metadata)))
    except (OSError, sqlite3.Error):
        result["telemetry"] = "unavailable"
    return result


def review_open():
    """The target of the active step or plan review round of this worktree that lacks a verdict, or None."""
    from tools import review as reviews
    from tools._lib import Problems, active_plan, in_worktree

    try:
        plan = active_plan() if in_worktree() else None
        if not plan:
            return None
        problems = Problems(plan)
        targets = dict.fromkeys(record["ids"][0] if record["type"] == "step reviewed" else "plan"
                                for record in problems.records if record["type"] in ("step reviewed", "plan reviewed"))
    except Fail:
        return None
    for target in targets:
        # a target without a round since its last boundary, such as the plan after a fix step, hides no later target
        try:
            if reviews.rounds(problems, target) and reviews.current(plan, problems, target).missing():
                return target
        except Fail:
            continue
    return None


def _restart_case():
    """A restarted round never drops below the tier of the round that it replaces."""
    from types import SimpleNamespace

    from tools import review as reviews

    problems = SimpleNamespace(records=[{"type": "step reviewed", "ids": ["S01", "0", "review", "tier=standard"]},
                                        {"type": "plan reviewed", "ids": ["0", "review"]}])
    return (reviews.restart_tier(problems, "S01", "light") == "standard" and reviews.restart_tier(problems, "S01", "deep") == "deep"
            and reviews.restart_tier(problems, "S02", "light") == "light" and reviews.restart_tier(problems, "plan", "light") == "light")


def promotion(derived, tier, reason):
    """The tier and the metadata of an intentional promotion above the derived tier."""
    if tier is None and reason is None:
        return derived, {}
    if tier is None or reason is None:
        fail("--promote and --reason belong together")
    words = reason.split()
    if not 3 <= len(words) <= 30 or "|" in reason:
        fail("--reason takes 3 to 30 words without |")
    if MODEL_TIERS.index(tier) <= MODEL_TIERS.index(derived):
        fail(f"--promote must name a tier above {derived}")
    return tier, {"promoted_from": derived, "reason": " ".join(words)}


def review_tier(target, scope="review", short=False):
    """The target round and its derived tier: the tier of the record, deep for the security scope, the tier of the short check."""
    from tools import review as reviews, step_close
    from tools._lib import in_worktree

    if not in_worktree():
        fail("run this command in the worktree of the plan")
    plan, problems = step_close.problem_context()
    active = reviews.current(plan, problems, target)
    name = f"{target} round {active.number}"
    if short:
        if scope != "review":
            fail("--short-check takes the scope review")
        if error := active.error():
            fail(error)
        tier = step_close.short_check_tier(target)
        if tier is None:
            fail(f"{name}: the short check has tier none: " + step_close.DOCUMENT_FIXES)
        return tier
    if scope not in active.scopes:
        fail(f"the scope {scope} is not required for {name}")
    if scope in active.verdicts:
        fail(f"{name} has its {scope} verdict already")
    if active.stale(plan, problems):
        fail(f"{name} is stale: restart the review with python -m tools.progress status")
    if scope == "security":
        return "deep"
    return reviews.routed_tier(active)


def review_request(options):
    """The request of the reviewer for the active round of one target, with an optional promotion."""
    tier, extra = promotion(review_tier(options.target, options.scope, options.short_check), options.promote, options.reason)
    selected = route(options.provider, options.profile, "reviewer", tier, task="security" if options.scope == "security" else None,
                     free_slots=options.free_slots, no_native=options.no_native)
    return request(selected, extra=extra)


def review_cases():
    """The tier of a review round from its start record, with and without the field `tier`, and the promotion rules."""
    from types import SimpleNamespace

    from tools import review as reviews

    def rounds(*starts):
        records = [{"type": "step reviewed", "ids": ["S01", *fields]} for fields in starts]
        problems = SimpleNamespace(records=records, rows=[])
        history = [("abc", "Step reviewed: P S01")]
        return reviews.current({"id": "P", "rel": "p"}, problems, "S01", history)

    def rejected(*args):
        try:
            promotion(*args)
        except Fail:
            return True
        return False

    first = rounds(["0", "review", "tier=deep"])
    later = rounds(["0", "review", "tier=deep"], ["0", "review", "security", "tier=standard"])
    old = rounds(["0", "review"])
    older = rounds(["0", "review"], ["0", "review", "security"])
    higher = promotion("standard", "deep", "The diff touches the lock order")
    return {
        "first round tier": (first.tier, first.scopes, reviews.routed_tier(first)) == ("deep", ["review"], "deep"),
        "routine later round": (later.tier, later.scopes, reviews.routed_tier(later)) == ("standard", ["review", "security"], "standard"),
        "old record": (old.tier, reviews.routed_tier(old), reviews.routed_tier(older)) == (None, "deep", "standard"),
        "restart keeps the tier": _restart_case(),
        "promotion": higher == ("deep", {"promoted_from": "standard", "reason": "The diff touches the lock order"}),
        "no promotion": promotion("light", None, None) == ("light", {}),
        "promotion pair": rejected("standard", "deep", None) and rejected("standard", None, "The diff touches the lock order"),
        "promotion bounds": rejected("standard", "standard", "The diff touches the lock order") and rejected("standard", "deep", "Too short")
                            and rejected("standard", "deep", "A reason | with a bar here") and rejected("standard", "deep", "word " * 31),
    }


def sample_pi(folder, **overrides):
    from tools._lib import write

    model = {"id": PI_MODEL, "contextWindow": PI_CONTEXT, "input": ["text"], "maxTokens": 8192}
    provider = {"baseUrl": STRATA + "/v1", "api": "openai-completions",
                "apiKey": "local", "models": [model], **overrides}
    write(Path(folder) / "models.json", json.dumps({"providers": {"strata": provider}}))
    return {"SETUP_PROVIDER": "pi", "PI_CODING_AGENT_DIR": str(folder), "SETUP_PROFILE": "local"}


def selftest():
    from tools._lib import write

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
    env = {"SETUP_PROVIDER": "claude", "SETUP_PROFILE": "fast"}
    security = choose("codex", "economy", task="security")
    expanded = choose("codex", task="implementation", escalate=["expanded-scope"])
    mixed = ["failed-verification", "conflicting-evidence"]
    conflict = choose("codex", escalate=mixed)
    missing = choose("codex", escalate=[*mixed, "missing-evidence"])
    serial = choose("codex", "fast", "setup-explorer", free_slots=0)
    disabled = choose("claude", "fast", "review-worker", no_native=True, free_slots=4)
    gravity = capabilities(choose("antigravity", task="architecture"))
    lead = choose("codex", agent=LEAD)
    cases = {
        "missing provider": rejected(),
        "unknown provider": rejected("another"),
        "unknown profile": rejected("codex", "another"),
        "no local cloud": all(rejected(name, "local") for name in PROVIDERS if name != "pi"),
        "session": route(project=project, environment=env)["model"] == "haiku",
        "provider mismatch": rejected("codex", environment=env),
        "local session": rejected("claude", "fast", environment={"SETUP_PROFILE": "local"}),
        "per-agent binding": choose("codex", "quality", "reviewer", "deep")["model"] == "review",
        "explicit binding": (codex["model"], codex["effort"], codex["limit"]) == ("gpt-6-luna", "high", 3),
        "class": (choose("antigravity")["model"], choose("antigravity")["limit"]) == ("flash", 3),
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
        "unknown role": rejected("codex", agent="another"),
        "lead team": (lead["agent"], lead["tier"], lead["teams"], lead["depth"]) == ("lead", "standard", True, 2) and "blocked" not in lead,
        "lead for a structure": choose("claude", agent=LEAD, task="architecture")["tier"] == "deep",
        "no lead without layers": choose("pi", agent=LEAD).get("blocked") and not choose("pi")["teams"],
        "no lead without a slot": choose("codex", agent=LEAD, free_slots=0)["blocked"] == NO_TEAM,
        "teams off": route("claude", project={"teams": "off"}, environment={}, agent=LEAD)["blocked"] == NO_TEAM,
        "teams off keeps agents": "blocked" not in route("claude", project={"teams": "off"}, environment={}, agent="implementor"),
        "agent class": gravity["client"]["agent_class"] == "pro" and "planner" in gravity["client"] and "executor" in gravity["client"],
    }
    for name in PROVIDERS:
        evidence = capabilities(choose(name))["local_evidence"]
        cases[name + " files"] = "reviewer" in evidence["agent_files"] and evidence["hooks_file_present"]
    preview = capabilities(choose("pi", free_slots=4), 4)
    cases["Pi offline"] = preview["client"]["native"] is None and preview["client"]["free_slots"] == 1 and preview["policy"].get("blocked")
    cases["Pi local only"] = all(rejected("pi", name) for name in PROFILES if name != "local")
    cases["Pi launcher"] = rejected(environment={"SETUP_PROVIDER": "pi"})
    project["models"]["pi"] = dict.fromkeys(MODEL_TIERS, "inherit")
    cases["Pi project override"] = rejected("pi")
    del project["models"]["pi"]
    temp = ROOT / "docs/milestones/tmp"
    temp.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=temp) as folder:
        try:
            request(missing, Path(folder))
            cases["blocked request"] = False
        except Fail:
            cases["blocked request"] = not list(Path(folder).iterdir())
        first = request(codex, Path(folder))
        second = request(codex, Path(folder))
        cases["distinct requests"] = first["marker"] != second["marker"] and "telemetry" not in first
        portable = sample_pi(folder)
        inline = choose(agent="setup-explorer", environment=portable, free_slots=8)
        cases["Pi local"] = (inline["model"] == pi.LOCAL_MODEL and inline["profile"] == "local" and inline["limit"] == 1
                             and inline["native"] and inline["stop_hook"] and not inline.get("blocked"))
        difficult = choose(environment=portable, escalate=mixed, free_slots=8)
        cases["Pi escalation"] = (difficult["model"] == pi.LOCAL_MODEL and difficult["limit"] == 1
                                  and "fresh context" in difficult["strategy"] and difficult["native"])
        cases["Pi full agent"] = all(not choose(environment=portable, task=task).get("blocked") for task in ("review", "implementation", "security"))
        cases["Pi session"] = rejected("codex", environment=portable) and rejected("pi", "local", environment={**portable, "SETUP_PROFILE": "fast"})
        model = {"id": PI_MODEL, "contextWindow": PI_CONTEXT}
        cases["Pi overrides"] = all(rejected(environment=sample_pi(folder, **change)) for change in (
            {"baseUrl": "https://example.org/v1"}, {"apiKey": "!command"}, {"api": "other"}, {"headers": {}},
            {"models": [model, model]}, {"models": [{**model, "id": "other"}]},
            {"models": [{**model, "contextWindow": 8192}]}, {"models": [{**model, "baseUrl": "https://example.org"}]},
        ))
        sample_pi(folder)
        path = Path(folder) / "models.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["providers"]["cloud"] = {}
        write(path, json.dumps(data))
        cases["Pi mixed providers"] = rejected(environment=portable)
        write(path, '{"providers": {}, "providers": {}}')
        cases["Pi malformed"] = rejected(environment=portable)
    cases.update(review_cases())
    errors = [name for name, result in cases.items() if not result]
    if errors:
        fail(f"routing selftest failed: {', '.join(errors)}")
    print(f"routing selftest passed: {len(cases)} checks")


def run(args):
    if args == ["selftest"]:
        return selftest()
    if args[:1] == ["review"]:
        parser = argparse.ArgumentParser(prog="python -m tools.routing review")
        parser.add_argument("target", help="a step id or plan")
        parser.add_argument("--scope", choices=["review", "security"], default="review")
        parser.add_argument("--short-check", action="store_true")
        parser.add_argument("--promote", choices=MODEL_TIERS)
        parser.add_argument("--reason")
        parser.add_argument("--provider", choices=PROVIDERS)
        parser.add_argument("--profile", choices=PROFILES)
        parser.add_argument("--free-slots", type=int)
        parser.add_argument("--no-native", action="store_true")
        print(json.dumps(review_request(parser.parse_args(args[1:]))))
        return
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
    if options.command != "capabilities" and (target := review_open()) and (options.agent == "reviewer" or options.task in ("review", "security")):
        fail(f"{target} has a review round without a verdict: use python -m tools.routing review {target}")
    selected = route(options.provider, options.profile, options.agent, options.tier, task=options.task,
                     escalate=options.escalate, free_slots=options.free_slots, no_native=options.no_native)
    if options.command == "capabilities":
        selected = capabilities(selected, options.free_slots, options.no_native)
    elif options.command == "request":
        selected = request(selected)
    print(json.dumps(selected))


if __name__ == "__main__":
    main(run)
