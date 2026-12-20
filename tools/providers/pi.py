import json
import re
import shutil
import subprocess
import time

from tools._lib import ROOT, milestone_logs, profile_project
from tools.antigravity_hook import ASK, ASK_REASON

LOCAL_DEFAULT = {"endpoint": "http://127.0.0.1:8080", "model": "strata/qwen4-35b-a3b-custom-qwen4-abliterated-iq3-xxs", "context": 262144}


def local_errors(project):
    """The errors of the optional [local] binding: the loopback endpoint, the model as provider/id and the context."""
    table = project.get("local", {})
    if not isinstance(table, dict) or set(table) - set(LOCAL_DEFAULT):
        return ["tools/project.toml: [local] holds only endpoint, model and context"]
    found = []
    endpoint, model, context = (table.get(key, LOCAL_DEFAULT[key]) for key in LOCAL_DEFAULT)
    if not isinstance(endpoint, str) or not re.fullmatch(r"http://(127\.0\.0\.1|localhost|\[::1\]):[0-9]{1,5}", endpoint) or not 0 < int(endpoint.rsplit(":", 1)[1]) < 65536:
        found.append("tools/project.toml: [local] endpoint must be a loopback HTTP address with a port and no path")
    if not isinstance(model, str) or not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.:-]+", model):
        found.append("tools/project.toml: [local] model must have the form provider/id")
    if type(context) is not int or context <= 0:
        found.append("tools/project.toml: [local] context must be a positive integer")
    return found


def local_values(project=None):
    """The endpoint, the model and the context of the local session: the [local] binding over the defaults."""
    project = profile_project() if project is None else project
    if local_errors(project):
        return dict(LOCAL_DEFAULT)
    return {**LOCAL_DEFAULT, **project.get("local", {})}


LOCAL_ENDPOINT, LOCAL_MODEL, LOCAL_CONTEXT = local_values().values()
EXTENSION = ".pi/extensions/setup-hooks.ts"
SETTINGS = ".pi/settings.json"
MCP = ".pi/mcp.json"
# the Pi runtime extensions that a session needs beside the generated files; the setup names them when they are absent
REQUIRED_RUNTIME_EXTENSIONS = ("agent", "AskUserQuestion", "web")
# the tools that a project Pi session enables by default; the runtime supplies agent, AskUserQuestion and web
DEFAULT_TOOLS = ("read", "bash", "edit", "write", "grep", "find", "agent", "AskUserQuestion", "web")

PLUGIN = r"""import { execFileSync, spawnSync } from "node:child_process"
import { homedir } from "node:os"
import { resolve } from "node:path"

const hooks = HOOKS
const localModel = MODEL
const endpoint = ENDPOINT + "/v1"
const refusal = "Use the local Strata model " + localModel + " on " + endpoint + "."

function local(model) {
  return model?.provider + "/" + model?.id === localModel &&
    model.api === "openai-completions" && model.baseUrl === endpoint
}

export default function setup(pi) {
  process.env.SETUP_PROVIDER = "pi"
  let root
  let startup
  let stopState = "initial"

  function payload(event, ctx) {
    const input = { ...event.input }
    if (typeof input.path === "string") {
      const path = input.path.replace(/^@/, "").replace(/^~(?=[/\\]|$)/, () => homedir())
      input.path = resolve(ctx.cwd, path)
    }
    const data = {
      cwd: ctx.cwd, session_id: ctx.sessionManager.getSessionId().replace(/[^a-zA-Z0-9_-]/g, "_"),
      tool_use_id: event.toolCallId, tool_name: event.toolName, tool_input: input,
    }
    if (process.env.SETUP_AGENT_TYPE) data.agent_type = process.env.SETUP_AGENT_TYPE
    if (process.env.SETUP_AGENT_ID) data.agent_id = process.env.SETUP_AGENT_ID
    return JSON.stringify(data)
  }

  function run(phase, event, ctx) {
    const data = payload(event, ctx)
    const messages = []
    for (const hook of hooks) {
      if (hook.event !== phase || !new RegExp("^(?:" + hook.matcher + ")$").test(event.toolName ?? "")) continue
      if (event.isError && hook.matcher !== ".*") continue
      const [program, ...args] = hook.command.split(" ")
      const result = spawnSync(program, args, {
        cwd: root, input: data, encoding: "utf8", timeout: hook.timeout * 1000,
        env: { ...process.env, PYTHONUTF8: "1" },
      })
      if (result.status !== 0) {
        messages.push(((result.stderr ?? "") + (result.stdout ?? "")).trim() || hook.command + " failed")
        if (phase === "pre_tool_use") break
      } else if (phase === "session_start") {
        messages.push(result.stdout.trim())
      }
    }
    return messages.join("\n")
  }

  function lastText(ctx) {
    try {
      const branch = ctx.sessionManager?.getBranch?.() ?? []
      for (let i = branch.length - 1; i >= 0; i -= 1) {
        const entry = branch[i]
        if (!entry || entry.type !== "message" || !entry.message || entry.message.role !== "assistant") continue
        const content = entry.message.content
        if (typeof content === "string") { if (content.trim()) return content.trim(); continue }
        if (!Array.isArray(content)) continue
        const text = content.filter((part) => Boolean(part) && typeof part === "object" && part.type === "text" && typeof part.text === "string").map((part) => part.text).join("\n").trim()
        if (text) return text
      }
    } catch {}
    return ""
  }

  pi.on("session_start", (event, ctx) => {
    root = execFileSync("git", ["rev-parse", "--show-toplevel"], { cwd: ctx.cwd, encoding: "utf8" }).trim()
    startup = process.env.SETUP_AGENT_TYPE ? "" : run("session_start", event, ctx)
  })

  pi.on("input", (_event, ctx) => {
    if (process.env.SETUP_PROFILE === "local" && !local(ctx.model)) {
      ctx.ui.notify(refusal, "error")
      return { action: "handled" }
    }
  })

  pi.on("before_provider_request", (event, ctx) => {
    if (process.env.SETUP_PROFILE === "local" && (!local(ctx.model) || event.payload?.model !== ctx.model.id)) {
      ctx.abort()
      ctx.ui.notify(refusal, "error")
      return {}
    }
  })

  pi.on("before_agent_start", () => {
    if (startup) {
      const content = startup
      startup = ""
      return { message: { customType: "setup", content, display: false } }
    }
  })

  pi.on("tool_call", async (event, ctx) => {
    if (process.env.SETUP_PROFILE === "local" && !local(ctx.model)) return { block: true, reason: refusal }
    if (!root) return { block: true, reason: "The setup needs a Git worktree." }
    const reason = run("pre_tool_use", event, ctx)
    if (reason) return { block: true, reason }
    if (event.toolName === "bash" && new RegExp(ASK_PATTERN).test(event.input.command)) {
      if (!ctx.hasUI || !await ctx.ui.confirm("Allow command?", event.input.command)) {
        return { block: true, reason: ASK_MESSAGE }
      }
    }
  })

  pi.on("tool_result", (event, ctx) => {
    const text = run("post_tool_use", event, ctx)
    if (text) return { isError: true, content: [...event.content, { type: "text", text }] }
  })

  pi.on("tool_execution_end", (event, ctx) => {
    if (root && event.isError && event.durationMs === undefined) run("post_tool_use", event, ctx)
  })

  pi.on("agent_before_settle", (event, ctx) => {
    const agent = process.env.SETUP_AGENT_TYPE
    if (!agent || stopState === "done" || event.aborted) return undefined
    if (!root) return undefined
    const data = {
      cwd: ctx.cwd, session_id: ctx.sessionManager.getSessionId().replace(/[^a-zA-Z0-9_-]/g, "_"),
      agent_type: agent, agent_id: process.env.SETUP_AGENT_ID ?? "",
      agent_transcript_path: String(ctx.sessionManager?.getSessionFile?.() ?? ""),
      last_assistant_message: lastText(ctx), stop_hook_active: stopState === "retry",
    }
    const result = spawnSync("python", ["-m", "tools.agent_report", "stop", "--provider", "pi"], {
      cwd: root, input: JSON.stringify(data), encoding: "utf8", timeout: 60000,
      env: { ...process.env, PYTHONUTF8: "1" },
    })
    if (stopState !== "retry" && result.status !== 0) {
      const message = ((result.stderr ?? "") + (result.stdout ?? "")).trim() || "The agent task cannot end yet. Commit the changes and end with the report as the final text."
      stopState = "retry"
      return { entries: [...(event.entries ?? []), { type: "custom_message", customType: "setup-stop-hook", content: message, display: false }], continue: true }
    }
    stopState = "done"
    return undefined
  })
}
"""


def settings():
    return json.dumps({"defaultTools": list(DEFAULT_TOOLS), "images": {"blockImages": False}}, indent=2) + "\n"


def servers(source):
    found = {}
    for server in source.get("mcp", []):
        env = server.get("env", [])
        if "url" in server:
            entry = {"url": server["url"]}
            if env:
                entry["headers"] = {"Authorization": f"Bearer ${{{env[0]}}}"}
        else:
            entry = {"command": server["command"], "args": server.get("args", [])}
            if env:
                entry["env"] = {name: f"${{{name}}}" for name in env}
        if server.get("used_for"):
            entry["description"] = server["used_for"]
        found[server["name"]] = entry
    return json.dumps({"mcpServers": found}, indent=2) + "\n"


def generate(source, matcher):
    hooks = [
        {**hook, "matcher": matcher(hook, "pi") or ".*"}
        for hook in source["hooks"]
        if hook["event"] == "session_start" or matcher(hook, "pi") is not None
    ]
    text = PLUGIN.replace("MODEL", json.dumps(LOCAL_MODEL)).replace("ENDPOINT", json.dumps(LOCAL_ENDPOINT)).replace("ASK_PATTERN", json.dumps(ASK.pattern)).replace("ASK_MESSAGE", json.dumps(ASK_REASON))
    return {
        EXTENSION: text.replace("HOOKS", json.dumps(hooks, indent=2)),
        SETTINGS: settings(),
        MCP: servers(source),
    }


CHECK = r"""
import assert from "node:assert/strict"

process.env.SETUP_PROFILE = "local"
const handlers = {}
setup({ on: (name, handler) => { handlers[name] = handler } })
const [provider, id] = localModel.split("/")
let aborted = false
const ctx = {
  cwd: process.cwd(), sessionManager: { getSessionId: () => process.argv[2], getBranch: () => [], getSessionFile: () => "" },
  model: { provider, id, baseUrl: endpoint, api: "openai-completions" },
  ui: { notify() {} }, abort() { aborted = true },
}
await handlers.session_start({}, ctx)
assert.equal(process.env.SETUP_PROVIDER, "pi")
const first = await handlers.before_agent_start({}, ctx)
assert.ok(first.message.content.trim())
assert.equal(await handlers.before_agent_start({}, ctx), undefined)
assert.equal(await handlers.input({}, ctx), undefined)
assert.equal(await handlers.before_provider_request({ payload: { model: id } }, ctx), undefined)
assert.equal(aborted, false)
for (const change of [{ provider: "cloud" }, { id: "other" }, { baseUrl: "https://example.org" }]) {
  const other = { ...ctx, model: { ...ctx.model, ...change } }
  assert.equal((await handlers.input({}, other)).action, "handled")
  aborted = false
  assert.deepEqual(await handlers.before_provider_request({ payload: { model: id } }, other), {})
  assert.equal(aborted, true)
}
delete process.env.SETUP_PROFILE
const cloud = { ...ctx, model: { ...ctx.model, provider: "deepseek", id: "deepseek-v4-pro", baseUrl: "https://api.deepseek.com/v1" } }
assert.equal(await handlers.input({}, cloud), undefined)
assert.equal(await handlers.tool_call({ toolName: "bash", input: { command: "git status" } }, cloud), undefined)
async function call(toolName, input) {
  const event = { toolName, input, toolCallId: "test-" + toolName }
  const decision = await handlers.tool_call(event, ctx)
  if (decision) {
    assert.equal(decision.block, true)
    await handlers.tool_execution_end({ toolName, toolCallId: event.toolCallId, isError: true }, ctx)
    return decision.reason
  }
  return await handlers.tool_result({ ...event, content: [], isError: false }, ctx)
}
process.env.SETUP_PROFILE = "local"
assert.match(await call("edit", { path: "MEMORY.md" }), /Generated file/)
assert.match(await call("write", { path: "../.codex/config.toml" }), /Generated file/)
assert.match(await call("bash", { command: "python -m tools.approve --answer yes && git status" }), /runs alone/)
assert.match(await call("bash", { command: "python -m tools.approve --answer yes" }), /user/)
assert.equal(await call("bash", { command: "git status" }), undefined)
assert.equal(await call("read", { path: "MEMORY.md", offset: 1, limit: 1 }), undefined)
"""


def selftest(source, matcher, expect):
    plugin = generate(source, matcher)[EXTENSION]
    expect("Pi includes the agent stop hook", "tools.agent_report" in plugin and "agent_before_settle" in plugin)
    expect("Pi keeps session context for the main session only", "process.env.SETUP_AGENT_TYPE ? \"\"" in plugin)
    expect("Pi includes session context", "tools.progress status" in plugin and "tools.memory_index show" in plugin)
    expect("Pi includes post-write and audit checks", "tools.post_write" in plugin and "tools.audit record" in plugin)
    if not shutil.which("node"):
        print("Pi extension execution needs Node.js. Skipping the client test.")
        return
    session = f"pi-selftest-{time.time_ns()}"
    log = milestone_logs() / f"{session}.jsonl"
    try:
        result = subprocess.run(
            ["node", "--input-type=module", "-", session], cwd=ROOT / "docs", input=plugin + CHECK, capture_output=True, text=True, encoding="utf-8"
        )
        expect("Pi injects context and guards model requests, edits and commands: " + result.stderr, result.returncode == 0)
        expect("Pi times completed and blocked calls", log.exists() and len(log.read_text(encoding="utf-8").splitlines()) == 6)
    finally:
        log.unlink(missing_ok=True)
        (milestone_logs() / f"{session}.pending.sqlite3").unlink(missing_ok=True)
