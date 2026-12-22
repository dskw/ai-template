import hashlib
import json
import re
import subprocess
import tempfile
import shutil
import os
import tomllib
from pathlib import Path

import yaml

from tools._lib import PROJECT_FILE, ROOT, agent_bindings, asked_lines, fail, main, profile_in_use, read, words, write
from tools.environment import portable
from tools.providers import antigravity, claude, codex, pi

SOURCE = ROOT / ".agents"
MANIFEST = SOURCE / ".generated" / "manifest.json"
SETTINGS = (codex.FINDING_RULE, ".codex/config.toml", ".mcp.json", ".agents/mcp_config.json", ".claude/settings.json", pi.SETTINGS, pi.MCP)
TIERS = ("light", "standard", "deep")
TOOLS = ("read", "edit", "write", "bash", "grep", "glob", "web", "agent")
EVENTS = ("session_start", "pre_tool_use", "post_tool_use", "subagent_stop")
EFFORTS = ("low", "medium", "high", "xhigh", "max")
MODULES = {"claude": claude, "codex": codex, "antigravity": antigravity, "pi": pi}
PROVIDERS = tuple(MODULES)
# the providers that have the hook event of a sub agent stop
SUBAGENT_STOP = ("claude", "codex", "pi")
# the generated files of a provider that reads the source folder itself
SOURCE_OUTPUTS = (".agents/agents/", ".agents/hooks.json", ".agents/mcp_config.json")
OUTPUT_ROOTS = (pi.EXTENSION, pi.SETTINGS, pi.MCP, ".claude/", ".codex/", "CLAUDE.md", ".mcp.json", *SOURCE_OUTPUTS)


def split(path):
    name = path.relative_to(ROOT).as_posix()
    text = read(path)
    end = text.find("\n---\n", 3)
    if not text.startswith("---\n") or end < 0:
        fail(f"{name}:1: the frontmatter is missing")
    try:
        meta = yaml.safe_load(text[4 : end + 1])
    except yaml.YAMLError as error:
        fail(f"{name}: the frontmatter is not valid YAML: {error}")
    if not isinstance(meta, dict):
        fail(f"{name}:1: the frontmatter must hold fields")
    return name, meta, text[end + 5 :].lstrip("\n")


def load_list(path):
    data = yaml.safe_load(read(path)) if path.exists() else None
    if data is not None and not (isinstance(data, list) and all(isinstance(item, dict) for item in data)):
        fail(f"{path.relative_to(ROOT).as_posix()}: the file must hold a list of entries")
    return data or []


def load_source():
    skills, agents = [], []
    for folder in sorted(path for path in (SOURCE / "skills").iterdir() if path.is_dir()):
        name, meta, _ = split(folder / "SKILL.md") if (folder / "SKILL.md").exists() else fail(f"{folder.name}: SKILL.md is missing")
        if meta.get("name") != folder.name or not meta.get("description"):
            fail(f"{name}: name must equal the folder name and description is necessary")
        if "tier" in meta and meta["tier"] not in TIERS:
            fail(f"{name}: tier must be one of {', '.join(TIERS)}")
        skills.append({"name": folder.name, "dir": folder, "tier": meta.get("tier")})
    for path in sorted((SOURCE / "source" / "agents").glob("*.md")):
        name, meta, body = split(path)
        if meta.get("name") != path.stem or not meta.get("description"):
            fail(f"{name}: name must equal the file name and description is necessary")
        if meta.get("tier") not in TIERS:
            fail(f"{name}: tier must be one of {', '.join(TIERS)}")
        tools = meta.get("tools")
        if not isinstance(tools, list) or not tools or any(tool not in TOOLS for tool in tools):
            fail(f"{name}: tools must be a list with a subset of {' '.join(TOOLS)}")
        for key in ("bash_allow", "edit_allow"):
            if key in meta and not (isinstance(meta[key], list) and all(isinstance(item, str) for item in meta[key])):
                fail(f"{name}: {key} must be a list of strings")
        agents.append({**meta, "body": body})
    hooks = load_list(SOURCE / "hooks.yaml")
    for number, hook in enumerate(hooks, 1):
        name = f".agents/hooks.yaml: entry {number}"
        if hook.get("event") not in EVENTS:
            fail(f"{name}: event must be one of {', '.join(EVENTS)}")
        if not re.fullmatch(r"python -m tools\.\w+( [\w-]+)*", str(hook.get("command"))):
            fail(f"{name}: command must have the form python -m tools.<name>")
        if not isinstance(hook.get("timeout"), int):
            fail(f"{name}: timeout must be a number of seconds")
        matcher = hook.get("matcher")
        if isinstance(matcher, dict) and not (matcher and set(matcher) <= set(PROVIDERS)):
            fail(f"{name}: a matcher per provider takes keys of {', '.join(PROVIDERS)}")
        if hook["event"] != "session_start" and not isinstance(matcher, (str, dict)):
            fail(f"{name}: matcher is necessary")
        if hook["event"] == "subagent_stop" and not (isinstance(matcher, dict) and set(matcher) <= set(SUBAGENT_STOP)):
            fail(f"{name}: subagent_stop takes a matcher per provider with keys of {', '.join(SUBAGENT_STOP)}")
    servers = load_list(SOURCE / "mcp.yaml")
    seen = set()
    for number, server in enumerate(servers, 1):
        name = f".agents/mcp.yaml: entry {number}"
        if not isinstance(server.get("name"), str) or not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", server["name"]):
            fail(f"{name}: name must have lower case letters, digits, '-' or '_'")
        if server["name"] in seen:
            fail(f"{name}: duplicate MCP registration")
        seen.add(server["name"])
        if ("command" in server) == ("url" in server):
            fail(f"{name}: one of command or url is necessary")
        if not portable(server.get("command", server.get("url"))) or not isinstance(server.get("args", []), list) or not all(map(portable, server.get("args", []))):
            fail(f"{name}: use portable commands and arguments without credentials")
        env = server.get("env", [])
        if not isinstance(env, list) or not all(re.fullmatch(r"[A-Z_][A-Z0-9_]*", str(item)) for item in env):
            fail(f"{name}: env must be a list of environment variable names, never a value")
        if "url" in server and len(env) > 1:
            fail(f"{name}: a url entry has max one env name, the bearer token")
        if not 1 <= words(str(server.get("used_for", ""))) <= 12:
            fail(f"{name}: used_for must have 1 to 12 words")
        unknown = set(server) - {"name", "command", "url", "args", "env", "used_for"}
        if unknown:
            fail(f"{name}: unknown field {' '.join(sorted(unknown))}")
    bound = models()
    tiers_of = {provider: {tier: value for tier, value in table.items() if tier in TIERS} for provider, table in bound.items()}
    names = {provider: {tier: model_of(value) for tier, value in tiers.items()} for provider, tiers in tiers_of.items()}
    efforts = {provider: {tier: value["effort"] for tier, value in tiers.items() if isinstance(value, dict) and "effort" in value} for provider, tiers in tiers_of.items()}
    return {"skills": skills, "agents": agents, "hooks": hooks, "mcp": servers, "models": names, "efforts": efforts, "bound": bound}


def model_of(value):
    """The model of a tier binding: the binding is the model name, or a table with `model` and `effort`."""
    return value["model"] if isinstance(value, dict) else value


def valid_binding(value):
    if isinstance(value, str):
        return bool(value.strip())
    if not isinstance(value, dict) or not set(value) <= {"model", "effort"}:
        return False
    return isinstance(value.get("model"), str) and bool(value["model"].strip()) and value.get("effort", EFFORTS[0]) in EFFORTS


def models():
    """The table in use per provider from [models] and [profiles] of the bindings: the binding of each tier, and a
    table of tiers per agent. A provider without a table runs each tier on the model of the session."""
    if not PROJECT_FILE.exists():
        return {}
    try:
        project = tomllib.loads(read(PROJECT_FILE))
    except tomllib.TOMLDecodeError as error:
        fail(f"tools/project.toml: {error}")
    errors = binding_errors(project)
    if errors:
        fail("\n".join(errors))
    return {provider: profile_in_use(project, provider)[1] for provider in project.get("models", {})}


def table_errors(tiers, place, provider):
    own = {key: value for key, value in tiers.items() if key not in TIERS} if isinstance(tiers, dict) else {}
    if not isinstance(tiers, dict) or not set(TIERS) <= set(tiers) or not all(valid_binding(tiers[tier]) for tier in TIERS):
        return [f"tools/project.toml: {place} maps each tier of {', '.join(TIERS)} to one model name, or to a table with model and an effort of {', '.join(EFFORTS)}"]
    if not all(isinstance(table, dict) and table and set(table) <= set(TIERS) and all(valid_binding(value) for value in table.values()) for table in own.values()):
        return [f"tools/project.toml: {place} takes a further key only as the name of an agent, with a table that binds tiers of {', '.join(TIERS)}"]
    values = [tiers[tier] for tier in TIERS] + [value for table in own.values() for value in table.values()]
    names = {model_of(value) for value in values}
    if provider == "antigravity" and not names <= set(antigravity.CLASSES):
        return [f"tools/project.toml: {place} takes a model class of {', '.join(antigravity.CLASSES)}"]
    return []


def set_profile(provider, name):
    """Sets the profile in use of a provider in the bindings and generates the provider files."""
    text = read(PROJECT_FILE)
    pattern = re.compile(rf'(\[models\.{re.escape(provider)}\]\nprofile = ")[^"\n]*(")')
    if not pattern.search(text):
        fail(f"tools/project.toml: [models.{provider}] names no profile in its first line")
    changed = pattern.sub(lambda match: match.group(1) + name + match.group(2), text)
    errors = binding_errors(tomllib.loads(changed))
    if errors:
        fail("\n".join(errors))
    write(PROJECT_FILE, changed)
    generate()
    print(f"profile of {provider}: {name}. Commit tools/project.toml and the generated files on the milestone branch")


def binding_errors(project):
    found = pi.local_errors(project)
    table = project.get("models", {})
    if not isinstance(table, dict):
        return found + ["tools/project.toml: [models] maps each provider to a table of the tiers"]
    for provider, tiers in table.items():
        if provider not in PROVIDERS:
            found.append(f"tools/project.toml: [models.{provider}] names no provider of {', '.join(PROVIDERS)}")
        elif provider == "pi":
            found.append("tools/project.toml: Pi uses the portable Strata profile. Remove [models.pi].")
        elif isinstance(tiers, dict) and "profile" in tiers:
            name, profiles = tiers["profile"], project.get("profiles")
            table = profiles.get(name, {}).get(provider) if set(tiers) == {"profile"} and isinstance(name, str) and isinstance(profiles, dict) and isinstance(profiles.get(name), dict) else None
            if table is None:
                found.append(f"tools/project.toml: [models.{provider}] names a profile only, and the profile needs the table [profiles.{name}.{provider}]")
            else:
                found += table_errors(table, f"[profiles.{name}.{provider}]", provider)
        else:
            found += table_errors(tiers, f"[models.{provider}]", provider)
    return found


def matcher(hook, provider):
    value = hook.get("matcher")
    return value.get(provider) if isinstance(value, dict) else value


def provider_source(source, provider):
    """The source of one provider: a hook with a matcher per provider and no key for this provider is left out."""
    hooks = [hook for hook in source["hooks"] if hook["event"] == "session_start" or matcher(hook, provider) is not None]
    return {**source, "hooks": hooks}


def source_hash(bound=None):
    digest = hashlib.sha256()
    digest.update(json.dumps(models() if bound is None else bound, sort_keys=True).encode("utf-8"))
    digest.update(json.dumps(pi.local_values(), sort_keys=True).encode("utf-8"))
    files = [path for path in SOURCE.rglob("*") if path.is_file() and source_input(path.relative_to(ROOT).as_posix())]
    for path in sorted(files + [ROOT / "AGENTS.md"], key=lambda item: item.relative_to(ROOT).as_posix()):
        digest.update(path.relative_to(ROOT).as_posix().encode("utf-8"))
        digest.update(path.read_bytes())
    return digest.hexdigest()


def source_input(name):
    return name in ("AGENTS.md", "tools/project.toml") or (name.startswith(".agents/") and not name.startswith((".agents/.generated/", *SOURCE_OUTPUTS)))


def manifest():
    return json.loads(read(MANIFEST)) if MANIFEST.exists() else {"source_hash": "", "files": []}


def generate():
    source = load_source()
    files = {}
    for name, module in MODULES.items():
        files.update(module.generate(provider_source(source, name), matcher))
    previous = manifest()
    settings = {}
    for name in SETTINGS:
        path = ROOT / name
        settings[name] = hashlib.sha256(files[name].encode()).hexdigest()
        if path.is_symlink() or not path.resolve().is_relative_to(ROOT):
            fail(f"{name}: unsafe provider settings path")
        if path.exists() and hashlib.sha256(read(path).encode()).hexdigest() not in (settings[name], previous.get("settings", {}).get(name)):
            fail(f"{name}: preserve local settings before regenerating provider files")
    hooks_file = ROOT / ".codex" / "hooks.json"
    hooks_before = hooks_file.read_bytes() if hooks_file.exists() else None
    for name in previous["files"]:
        if name.startswith(OUTPUT_ROOTS) and name not in files and (ROOT / name).is_file():
            (ROOT / name).unlink()
    for name, content in files.items():
        path = ROOT / name
        if isinstance(content, bytes):
            path.parent.mkdir(parents=True, exist_ok=True)
            if not path.exists() or path.read_bytes() != content:
                path.write_bytes(content)
        elif not path.exists() or read(path) != content:
            write(path, content)
    for root in (".claude", ".codex", ".agents/agents"):
        folders = sorted((path for path in (ROOT / root).rglob("*") if path.is_dir()), reverse=True)
        for folder in folders:
            if not any(folder.iterdir()):
                folder.rmdir()
    write(MANIFEST, json.dumps({"source_hash": source_hash(source["bound"]), "files": sorted(files), "settings": settings}, indent=2) + "\n")
    if source["mcp"]:
        print("MCP: registrations need trust and a functional call in the provider session.")
    print("Pi: needs the runtime extensions " + ", ".join(pi.REQUIRED_RUNTIME_EXTENSIONS) + " beside the generated files.")
    print(f"generated {len(files)} provider files")
    if hooks_before is not None and hooks_before != hooks_file.read_bytes():
        print("Codex: the hooks changed, approve them again in /hooks")


def check_errors():
    data = manifest()
    if data["source_hash"] != source_hash():
        return ["the provider files are stale, run python -m tools.provider"]
    errors = [f"{name}: the generated file is missing, run python -m tools.provider" for name in data["files"] if not (ROOT / name).is_file()]
    for name in SETTINGS:
        if (ROOT / name).is_file() and hashlib.sha256(read(ROOT / name).encode()).hexdigest() != data.get("settings", {}).get(name):
            errors.append(f"{name}: provider settings differ from the generated copy")
    return errors


def run(args):
    if args == ["selftest"]:
        return selftest()
    if args == ["check"]:
        errors = check_errors()
        if errors:
            fail("\n".join(errors))
        print("provider ok")
    elif not args:
        generate()
    elif len(args) == 3 and args[0] == "profile":
        set_profile(args[1], args[2])
    else:
        fail("usage: python -m tools.provider [check | selftest | profile <provider> <name>]")


SAMPLE_SKILL = """---
name: sample-show
description: Shows a sample.
tier: light
---
# sample-show

1. Start the `reviewer` agent on the tier `standard` for a later round.
2. Start the `implementor` agent for a code step.
"""


def sample_source(folder, tiers):
    skill = Path(folder) / "sample-show"
    skill.mkdir(parents=True, exist_ok=True)
    (skill / "SKILL.md").write_bytes(SAMPLE_SKILL.encode("utf-8"))
    agent = {"name": "reviewer", "description": "Reviews.", "tier": "deep", "tools": ["read"], "body": "You review.\n"}
    return {"skills": [{"name": "sample-show", "dir": skill, "tier": "light"}], "agents": [agent], "hooks": [], "mcp": [], "models": tiers}


def selftest():
    bound = {
        "claude": {"light": "small-a", "standard": "middle-a", "deep": "large-a"},
        "codex": {"light": "small-b", "standard": "middle-b", "deep": "large-b"},
        "antigravity": {"light": "flash", "standard": "pro", "deep": "pro"},
    }
    changed = {**bound, "claude": {**bound["claude"], "light": "small-new"}}
    failures, checks = [], []

    def expect(title, condition):
        checks.append(title)
        if not condition:
            failures.append(title)

    def head(text):
        return text.split("\n---\n")[0].split("\n")

    with tempfile.TemporaryDirectory() as folder:
        files = {}
        for module in MODULES.values():
            files.update(module.generate(sample_source(folder, bound), matcher))
        skill = files[".claude/skills/sample-show/SKILL.md"].decode("utf-8")
        expect("the claude skill names the model of its tier", "model: small-a" in head(skill) and "tier: light" not in head(skill))
        expect("the claude skill names the model of an agent start", "tier `standard` (model `middle-a`)" in skill)
        expect("the claude agent takes the model of its tier", "model: large-a" in head(files[".claude/agents/reviewer.md"]))
        codex_agent = files[".codex/agents/reviewer.toml"].split("\n")
        expect("the codex agent accepts the model and effort of its start", not any(line.startswith(("model =", "model_reasoning_effort =")) for line in codex_agent))
        source = sample_source(folder, bound)
        for name in ("setup-explorer", "review-worker"):
            _, meta, body = split(SOURCE / "source" / "agents" / f"{name}.md")
            source["agents"].append({**meta, "body": body})
        made = {path: data for module in MODULES.values() for path, data in module.generate(source, matcher).items()}
        for agent in source["agents"][1:]:
            name = agent["name"]
            expect(f"Antigravity limits {name} to read", yaml.safe_load(made[f".agents/agents/{name}.md"].split("---")[1])["tools"] == ["read_file"])
            expect(f"Claude limits {name} to read", yaml.safe_load(made[f".claude/agents/{name}.md"].split("---")[1])["tools"] == "Read")
            instructions = tomllib.loads(made[f".codex/agents/{name}.toml"])["developer_instructions"]
            expect(f"Codex limits {name} to read", "Use only these tools: read." in instructions and "Do not run commands." in instructions and "Do not edit" in instructions and ": ." not in instructions)
        agent_head = head(files[".agents/agents/reviewer.md"])
        expect("the antigravity agent takes the class of its tier and its tools", "model: pro" in agent_head and "- read_file" in agent_head and "- send_message" in agent_head and "mainAgent: false" in agent_head)
        later = claude.generate(sample_source(folder, changed), matcher)[".claude/skills/sample-show/SKILL.md"].decode("utf-8")
        expect("a new light model reaches the skill", "model: small-new" in head(later))
        with_effort = {**sample_source(folder, bound), "efforts": {"claude": {"deep": "high", "standard": "medium"}, "codex": {"deep": "medium"}}}
        effort_files = {**claude.generate(with_effort, matcher), **codex.generate(with_effort, matcher)}
        expect("the claude agent takes the effort of its tier", "effort: high" in head(effort_files[".claude/agents/reviewer.md"]))
        expect("the claude skill names the effort of an agent start", "tier `standard` (model `middle-a`, effort `medium`)" in effort_files[".claude/skills/sample-show/SKILL.md"].decode("utf-8"))
        expect("a bound codex effort stays overridable at the start", "model_reasoning_effort =" not in effort_files[".codex/agents/reviewer.toml"])
        expect("an agent without a bound effort names none", not any(line.startswith("effort:") for line in head(files[".claude/agents/reviewer.md"])))
        unbound = {}
        for module in MODULES.values():
            unbound.update(module.generate(sample_source(folder, {}), matcher))
        expect("an unbound claude agent inherits the model of the session", "model: inherit" in head(unbound[".claude/agents/reviewer.md"]))
        expect("an unbound claude skill names no model", not any(line.startswith("model:") for line in head(unbound[".claude/skills/sample-show/SKILL.md"].decode("utf-8"))))
        expect("an unbound codex agent names no model", not any(line.startswith("model =") for line in unbound[".codex/agents/reviewer.toml"].split("\n")))
        expect("an unbound antigravity agent inherits the model of the session", "model: inherit" in head(unbound[".agents/agents/reviewer.md"]))
    expect("a change of [models] makes the provider files stale", source_hash(bound) != source_hash(changed))
    read_hook = {"hooks": [{"event": "post_tool_use", "matcher": {"claude": "Read", "pi": "read"}, "command": "python -m tools.audit record", "timeout": 10}]}
    expect("a hook without a key of a provider is left out for it", provider_source(read_hook, "codex")["hooks"] == [] and len(provider_source(read_hook, "claude")["hooks"]) == 1)
    with tempfile.TemporaryDirectory() as folder:
        stop_hook = {"event": "subagent_stop", "matcher": {"claude": ".*", "codex": ".*"}, "command": "python -m tools.agent_report stop", "timeout": 60}
        stop_source = {**sample_source(folder, {}), "hooks": [stop_hook]}
        stop_files = {}
        write_hook = {"event": "pre_tool_use", "matcher": {"claude": "Write", "antigravity": "write_file"}, "command": "python -m tools.pre_write", "timeout": 30}
        token_server = {"name": "token", "url": "https://example.com/mcp", "env": ["TOKEN"], "used_for": "A sample"}
        stop_source = {**stop_source, "hooks": [stop_hook, write_hook], "mcp": [{"name": "local", "command": "run", "used_for": "A sample"}, token_server]}
        for name, module in MODULES.items():
            stop_files.update(module.generate(provider_source(stop_source, name), matcher))
        own_hooks = json.loads(stop_files[".agents/hooks.json"])
        own_write = own_hooks["setup-01"]["PreToolUse"][0]
        expect("antigravity gets a hook behind its adapter", own_write["matcher"] == "write_file" and own_write["hooks"][0]["command"] == "python -m tools.antigravity_hook pre_write")
        expect("antigravity gets the hook of the ask rule", own_hooks["setup-ask"]["PreToolUse"][0]["matcher"] == "run_command")
        expect("antigravity leaves a server with an environment variable out", json.loads(stop_files[".agents/mcp_config.json"]) == {"mcpServers": {"local": {"command": "run", "args": []}}})
        stop_settings = json.loads(stop_files[".claude/settings.json"])["hooks"]
        expect("claude gets the hook of a sub agent stop", stop_settings.get("SubagentStop", [{}])[0].get("matcher") == ".*")
        expect("codex gets the hook of a sub agent stop", bool(json.loads(stop_files[".codex/hooks.json"])["hooks"].get("SubagentStop")))
        expect("Pi gets the hook of a sub agent stop and Antigravity leaves it out", "agent_before_settle" in stop_files[pi.EXTENSION] and "tools.agent_report" in stop_files[pi.EXTENSION] and "agent_report" not in stop_files[".agents/hooks.json"])
    from tools import fixture
    from tools.setup_finding_test import check_permissions

    check_permissions(ROOT)
    source_hooks = load_list(SOURCE / "hooks.yaml")
    pi.selftest(provider_source({"hooks": source_hooks}, "pi"), matcher, expect)
    expect("Pi rejects project model overrides", bool(binding_errors({"models": {"pi": bound["codex"]}})))
    command_guards = [hook for hook in source_hooks if hook["event"] == "pre_tool_use" and hook["command"] == "python -m tools.agent_guard bash"]
    expect("the codex command guard matches its canonical tool name", any(re.search(matcher(hook, "codex") or r"(?!)", "Bash") for hook in command_guards))
    for tier, effort in (("light", "low"), ("standard", "medium"), ("deep", "high")):
        expect(f"the codex start prints the model and effort of its {tier} tier", asked_lines("reviewer", tier, {"models": {"codex": bound["codex"]}}) == [f"codex: model {bound['codex'][tier]}, effort {effort}"])
    with tempfile.TemporaryDirectory() as folder:
        hooks = [
            {"event": "session_start", "command": "python -m tools.progress status", "timeout": 30},
            *command_guards,
            {"event": "pre_tool_use", "matcher": {"codex": "apply_patch"}, "command": "python -m tools.pre_write", "timeout": 30},
            *(hook for hook in source_hooks if hook["command"] in ("python -m tools.agent_report background", "python -m tools.agent_report stop")),
        ]
        made = codex.generate(provider_source({**sample_source(folder, bound), "hooks": hooks}, "codex"), matcher)
        generated_hooks = json.loads(made[".codex/hooks.json"])["hooks"]
        for cwd in (ROOT, ROOT / "docs"):
            start = generated_hooks["SessionStart"][0]["hooks"][0]["command"]
            result = subprocess.run(start, shell=True, cwd=cwd, capture_output=True, text=True, encoding="utf-8")
            expect(f"the generated start hook runs from {cwd.name}", result.returncode == 0)
            if not PROJECT_FILE.exists():
                expect(f"startup from {cwd.name} requests project initialization", "not initialized, run project-init" in result.stdout)
            guards = generated_hooks["PreToolUse"]
            payload = {"tool_name": "Bash", "agent_type": "reviewer", "tool_input": {"command": "python -m tools.setup"}}
            result = subprocess.run(guards[0]["hooks"][0]["command"], shell=True, cwd=cwd, input=json.dumps(payload), capture_output=True, text=True, encoding="utf-8")
            expect(f"the generated command hook rejects a forbidden command from {cwd.name}", result.returncode == 2 and "runs only one command" in result.stderr)
            name = ".codex/config.toml" if cwd == ROOT else "MEMORY.md"
            payload = {"cwd": str(cwd), "tool_name": "apply_patch", "tool_input": {"command": f"*** Begin Patch\n*** Update File: {name}\n@@\n-old\n+new\n*** End Patch"}}
            result = subprocess.run(guards[1]["hooks"][0]["command"], shell=True, cwd=cwd, input=json.dumps(payload), capture_output=True, text=True, encoding="utf-8")
            expect(f"the generated write hook protects a generated file from {cwd.name}", result.returncode == 2 and "Generated file" in result.stderr)
        payload = {"agent_type": "implementor", "tool_input": {"command": "python -m tools.test", "run_in_background": True}}
        result = subprocess.run(guards[2]["hooks"][0]["command"], shell=True, cwd=ROOT, input=json.dumps(payload), capture_output=True, text=True, encoding="utf-8")
        expect("the generated background hook refuses a test without a project-specific command", result.returncode == 2 and "foreground" in result.stderr)
        checkout = Path(folder) / "checkout"
        checkout.mkdir()
        fixture.share()
        env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
        subprocess.run(["git", "init", "-q"], cwd=checkout, env=env, check=True)
        write(checkout / "tools/_lib.py", read(ROOT / "tools/_lib.py"))
        shutil.copytree(ROOT / ".agents/source", checkout / ".agents/source")
        (checkout / "docs").mkdir()
        command = generated_hooks["SubagentStop"][0]["hooks"][0]["command"]
        tmp = checkout / "docs/milestones/tmp"
        for cwd in (checkout, checkout / "docs"):
            agent_id = "selftest-" + cwd.name
            payload = {"agent_type": "reviewer", "agent_id": agent_id, "cwd": str(checkout), "last_assistant_message": "Codex generated hook report"}
            result = subprocess.run(command, shell=True, cwd=cwd, env=env, input=json.dumps(payload), capture_output=True, text=True, encoding="utf-8")
            reports = list((tmp / "reports").glob(f"*-reviewer-{agent_id}.md"))
            expect(f"the generated Codex stop hook saves its final report from {cwd.name}", result.returncode == 0 and len(reports) == 1 and read(reports[0]) == "Codex generated hook report\n")
        expect("both stops use isolated logs", len(read(tmp / "logs/agent-runs.jsonl").splitlines()) == 2 and (tmp / "logs/agent-requests.sqlite3").is_file())
    expect("a local binding passes", binding_errors({"local": {"endpoint": "http://127.0.0.1:9000", "model": "a/b", "context": 4096}}) == [])
    expect("a bad local binding fails", all(binding_errors({"local": value}) for value in (
        {"endpoint": "https://example.org"}, {"endpoint": "http://127.0.0.1:80/x"}, {"endpoint": "http://127.0.0.1:0"}, {"endpoint": "http://127.0.0.1:70000"}, {"model": "plain"}, {"context": 0}, {"context": "big"}, {"other": 1})))
    expect("a complete binding passes", binding_errors({"models": bound}) == [])
    expect("a missing tier fails", len(binding_errors({"models": {"claude": {"light": "a", "deep": "b"}}})) == 1)
    expect("an unknown provider fails", len(binding_errors({"models": {"other": bound["claude"]}})) == 1)
    profiles = {"small": {"claude": {"light": "a", "standard": "b", "deep": {"model": "b", "effort": "xhigh"}, "reviewer": {"standard": {"model": "b", "effort": "high"}}}}}
    project = {"models": {"claude": {"profile": "small"}}, "profiles": profiles}
    expect("a profile with a table of an agent passes", binding_errors(project) == [])
    expect("a profile without its table fails", len(binding_errors({"models": {"claude": {"profile": "other"}}, "profiles": profiles})) == 1)
    expect("a table of an agent with an unknown tier fails", len(binding_errors({"models": {"claude": {**profiles["small"]["claude"], "reviewer": {"huge": "a"}}}})) == 1)
    with tempfile.TemporaryDirectory() as folder:
        table = profile_in_use(project, "claude")[1]
        own = {**sample_source(Path(folder), {"claude": {"light": "a", "standard": "b", "deep": "b"}}), "efforts": {"claude": {"deep": "xhigh"}}, "bound": {"claude": table}}
        own["agents"].append({"name": "implementor", "description": "Implements.", "tier": "deep", "tools": ["read"], "body": "You implement.\n"})
        made = claude.generate(own, matcher)
        skill = made[".claude/skills/sample-show/SKILL.md"].decode("utf-8")
        expect("the skill names the binding of the agent that its line starts", "the `reviewer` agent on the tier `standard` (model `b`, effort `high`)" in skill)
        expect("the agent file takes the binding of its tier", "effort: xhigh" in head(made[".claude/agents/reviewer.md"]))
        expect("the models and the efforts of an agent hold its own tiers", agent_bindings(own, "claude", "reviewer")[1] == {"deep": "xhigh", "standard": "high"})
    tables = {"light": "a", "standard": {"model": "b", "effort": "high"}, "deep": {"model": "c"}}
    expect("a binding with a model and an effort passes", binding_errors({"models": {"claude": tables}}) == [])
    expect("an unknown effort fails", len(binding_errors({"models": {"claude": {**tables, "deep": {"model": "c", "effort": "huge"}}}})) == 1)
    expect("a model name in place of a class fails for antigravity", len(binding_errors({"models": {"antigravity": bound["claude"]}})) == 1)
    if failures:
        fail("provider selftest failed:\n" + "\n".join(failures))
    print(f"provider selftest passed: {len(checks)} checks")


if __name__ == "__main__":
    main(run)
