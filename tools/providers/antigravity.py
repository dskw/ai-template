import json

import yaml

from tools._lib import agent_bindings
from tools.providers.codex import restrictions

# the documentation names no search tool, and an unknown tool name can hang a sub agent: such an agent searches
# through the shell tool
TOOLS = {
    "read": ["read_file"],
    "edit": ["edit_file"],
    "write": ["write_file"],
    "bash": ["run_command"],
    "grep": [],
    "glob": [],
    "web": ["search_web"],
    "agent": ["invoke_subagent"],
}
# a tier binds to a model class, which the provider resolves to its current model
CLASSES = ("inherit", "flash", "pro")
EVENTS = {"session_start": "SessionStart", "pre_tool_use": "PreToolUse", "post_tool_use": "PostToolUse"}
ADAPTER = "python -m tools.antigravity_hook"


def agent_file(agent, models):
    names = [name for tool in agent["tools"] for name in TOOLS[tool]]
    if not (agent["tools"] == ["read"] and agent.get("bash_allow") == [] and agent.get("edit_allow") == []):
        names.append("send_message")
    meta = {
        "name": agent["name"],
        "description": agent["description"],
        "tools": list(dict.fromkeys(names)),
        "model": models.get(agent["tier"], "inherit"),
        "mainAgent": False,
        "subagent": True,
    }
    body = agent["body"].rstrip() + "\n" + restrictions(agent) + "\n"
    return "---\n" + yaml.safe_dump(meta, sort_keys=False, allow_unicode=True, width=1000) + "---\n\n" + body


def handler(command, timeout):
    """The hook tool runs behind the adapter, which maps the hook input and the answer of this provider."""
    return {"type": "command", "command": command.replace("python -m tools.", f"{ADAPTER} ", 1), "timeout": timeout}


def hooks_file(source, matcher):
    hooks = {}
    for number, hook in enumerate(source["hooks"], 1):
        if hook["event"] not in EVENTS:
            continue
        entry = handler(hook["command"], hook["timeout"])
        if hook["event"] != "session_start":
            entry = {"matcher": matcher(hook, "antigravity"), "hooks": [entry]}
        hooks[f"setup-{number:02d}"] = {EVENTS[hook["event"]]: [entry]}
    ask = {"matcher": "run_command", "hooks": [{"type": "command", "command": f"{ADAPTER} ask", "timeout": 10}]}
    hooks["setup-ask"] = {"PreToolUse": [ask]}
    return json.dumps(hooks, indent=2) + "\n"


def servers(source):
    """The MCP servers without a name of an environment variable: the provider documents no expansion of one."""
    found = {}
    for server in source["mcp"]:
        if server.get("env"):
            print(f"Antigravity: the MCP server {server['name']} is left out, it needs an environment variable")
        elif "url" in server:
            found[server["name"]] = {"serverUrl": server["url"]}
        else:
            found[server["name"]] = {"command": server["command"], "args": server.get("args", [])}
    return found


def generate(source, matcher):
    files = {f".agents/agents/{agent['name']}.md": agent_file(agent, agent_bindings(source, "antigravity", agent["name"])[0]) for agent in source["agents"]}
    files[".agents/hooks.json"] = hooks_file(source, matcher)
    files[".agents/mcp_config.json"] = json.dumps({"mcpServers": servers(source)}, indent=2) + "\n"
    return files
