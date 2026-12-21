import json
import re

import yaml

from tools._lib import TOOL_COMMIT, agent_bindings
from tools.providers import FINDING_COMMAND

TOOLS = {
    "read": ["Read"],
    "edit": ["Edit"],
    "write": ["Write"],
    "bash": ["Bash"],
    "grep": ["Grep"],
    "glob": ["Glob"],
    "web": ["WebFetch", "WebSearch"],
    "agent": ["Agent"],
}
# the harness asks the user before a command that passes an answer of the user, or that reaches a guarded write
# without one: through the variable of a tool commit, or through a module of the tools in a line of code
ASK_RULES = [
    "Bash(*--answer*)",
    "Bash(*--confirmed*)",
    "Bash(* --answer yes)",
    "Bash(* --answer no)",
    "Bash(* --answer y)",
    "Bash(* --answer n)",
    "Bash(* --answer \"*\")",
    "Bash(* --answer '*')",
    "Bash(* --answer=*)",
    f"Bash(*{TOOL_COMMIT}*)",
    "Bash(*import tools*)",
    "Bash(*from tools.*)",
    "Bash(*from tools import*)",
]
EVENTS = {
    "session_start": "SessionStart",
    "pre_tool_use": "PreToolUse",
    "post_tool_use": "PostToolUse",
    "subagent_stop": "SubagentStop",
}


def command_hook(command, timeout=None):
    hook = {"type": "command", "command": command}
    if timeout:
        hook["timeout"] = timeout
    return hook


def agent_file(agent, models, efforts=None):
    meta = {
        "name": agent["name"],
        "description": agent["description"],
        "tools": ", ".join(name for tool in agent["tools"] for name in TOOLS[tool]),
        "model": models.get(agent["tier"], "inherit"),
    }
    if agent["tier"] in (efforts or {}):
        meta["effort"] = efforts[agent["tier"]]
    return "---\n" + yaml.safe_dump(meta, sort_keys=False, allow_unicode=True, width=1000) + "---\n\n" + agent["body"]


def skill_file(text, tier, models, efforts=None, own=None):
    """The skill copy names the model of its tier in place of the tier, and the model and the bound effort next to
    each tier of an agent start. `own` maps an agent to its models and efforts: a tier takes those of the last agent
    that its line names before it."""
    efforts, own = efforts or {}, own or {}
    head, separator, body = text.partition("\n---\n")
    head = re.sub(r"\ntier: \w+", "", head)
    if tier in models:
        head += f"\nmodel: {models[tier]}"

    def named(match):
        name = match.group(1)
        line = body[body.rfind("\n", 0, match.start()) + 1 : match.start()]
        place, agent = max(((line.rfind(f"`{agent}`"), agent) for agent in own), default=(-1, ""))
        tier_models, tier_efforts = own[agent] if place >= 0 else (models, efforts)
        if name not in tier_models:
            return match.group(0)
        effort = f", effort `{tier_efforts[name]}`" if name in tier_efforts else ""
        return f"{match.group(0)} (model `{tier_models[name]}`{effort})"

    return head + separator + re.sub(r"tier `(\w+)`", named, body)


def server_entry(server):
    env = server.get("env", [])
    if "url" in server:
        entry = {"type": "http", "url": server["url"]}
        if env:
            entry["headers"] = {"Authorization": f"Bearer ${{{env[0]}}}"}
        return entry
    entry = {"command": server["command"], "args": server.get("args", [])}
    if env:
        entry["env"] = {name: f"${{{name}}}" for name in env}
    return entry


def generate(source, matcher):
    models = source["models"].get("claude", {})
    efforts = source.get("efforts", {}).get("claude", {})
    own = {agent["name"]: agent_bindings(source, "claude", agent["name"]) for agent in source["agents"]}
    files = {"CLAUDE.md": "@AGENTS.md\n"}
    for skill in source["skills"]:
        for path in sorted(skill["dir"].rglob("*")):
            if path.is_file():
                content = path.read_bytes()
                if path == skill["dir"] / "SKILL.md":
                    content = skill_file(content.decode("utf-8"), skill["tier"], models, efforts, own).encode("utf-8")
                files[f".claude/skills/{skill['name']}/{path.relative_to(skill['dir']).as_posix()}"] = content
    for agent in source["agents"]:
        files[f".claude/agents/{agent['name']}.md"] = agent_file(agent, *own[agent["name"]])
    hooks = {}
    for hook in source["hooks"]:
        group = {"hooks": [command_hook(hook["command"], hook["timeout"])]}
        if hook["event"] != "session_start":
            group = {"matcher": matcher(hook, "claude"), **group}
        hooks.setdefault(EVENTS[hook["event"]], []).append(group)
    permissions = {"ask": ASK_RULES, "allow": [f"Bash({' '.join(FINDING_COMMAND)} *)"]}
    settings = {"autoMemoryEnabled": False, "env": {"PYTHONUTF8": "1"}, "permissions": permissions, "hooks": hooks}
    files[".claude/settings.json"] = json.dumps(settings, indent=2) + "\n"
    servers = {server["name"]: server_entry(server) for server in source["mcp"]}
    files[".mcp.json"] = json.dumps({"mcpServers": servers}, indent=2) + "\n"
    return files
