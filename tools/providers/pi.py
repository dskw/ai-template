import json
import shutil
import subprocess
import time

from tools._lib import ROOT, milestone_logs
from tools.antigravity_hook import ASK, ASK_REASON

LOCAL_MODEL = "strata/qwen4-35b-a3b-custom-qwen4-abliterated-iq3-xxs"
EXTENSION = ".pi/extensions/setup-hooks.ts"

PLUGIN = r"""import { execFileSync, spawnSync } from "node:child_process"
import { homedir } from "node:os"
import { resolve } from "node:path"

const hooks = HOOKS
const localModel = MODEL
const refusal = "Use the local Strata model " + localModel + " on http://127.0.0.1:8080/v1."

function local(model) {
  return model?.provider + "/" + model?.id === localModel &&
    model.api === "openai-completions" && model.baseUrl === "http://127.0.0.1:8080/v1"
}

export default function setup(pi) {
  process.env.SETUP_PROVIDER = "pi"
  let root
  let startup

  function run(phase, event, ctx) {
    const input = { ...event.input }
    if (typeof input.path === "string") {
      const path = input.path.replace(/^@/, "").replace(/^~(?=[/\\]|$)/, () => homedir())
      input.path = resolve(ctx.cwd, path)
    }
    const payload = JSON.stringify({
      cwd: ctx.cwd, session_id: ctx.sessionManager.getSessionId().replace(/[^a-zA-Z0-9_-]/g, "_"),
      tool_use_id: event.toolCallId, tool_name: event.toolName, tool_input: input,
    })
    const messages = []
    for (const hook of hooks) {
      if (hook.event !== phase || !new RegExp("^(?:" + hook.matcher + ")$").test(event.toolName ?? "")) continue
      if (event.isError && hook.matcher !== ".*") continue
      const [program, ...args] = hook.command.split(" ")
      const result = spawnSync(program, args, {
        cwd: root, input: payload, encoding: "utf8", timeout: hook.timeout * 1000,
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

  pi.on("session_start", (event, ctx) => {
    root = execFileSync("git", ["rev-parse", "--show-toplevel"], { cwd: ctx.cwd, encoding: "utf8" }).trim()
    startup = run("session_start", event, ctx)
  })

  pi.on("input", (_event, ctx) => {
    if (!local(ctx.model)) {
      ctx.ui.notify(refusal, "error")
      return { action: "handled" }
    }
  })

  pi.on("before_provider_request", (event, ctx) => {
    if (!local(ctx.model) || event.payload?.model !== ctx.model.id) {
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
    if (!local(ctx.model)) return { block: true, reason: refusal }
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
}
"""


def generate(source, matcher):
    hooks = [
        {**hook, "matcher": matcher(hook, "pi") or ".*"}
        for hook in source["hooks"]
        if hook["event"] == "session_start" or matcher(hook, "pi") is not None
    ]
    text = PLUGIN.replace("MODEL", json.dumps(LOCAL_MODEL)).replace("ASK_PATTERN", json.dumps(ASK.pattern)).replace("ASK_MESSAGE", json.dumps(ASK_REASON))
    return {EXTENSION: text.replace("HOOKS", json.dumps(hooks, indent=2))}


CHECK = r"""
import assert from "node:assert/strict"

const handlers = {}
setup({ on: (name, handler) => { handlers[name] = handler } })
const [provider, id] = localModel.split("/")
let aborted = false
const ctx = {
  cwd: process.cwd(), sessionManager: { getSessionId: () => process.argv[2] },
  model: { provider, id, baseUrl: "http://127.0.0.1:8080/v1", api: "openai-completions" },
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
assert.match(await call("edit", { path: "MEMORY.md" }), /Generated file/)
assert.match(await call("write", { path: "../.codex/config.toml" }), /Generated file/)
assert.match(await call("bash", { command: "python -m tools.approve --answer yes && git status" }), /runs alone/)
assert.match(await call("bash", { command: "python -m tools.approve --answer yes" }), /user/)
assert.equal(await call("bash", { command: "git status" }), undefined)
assert.equal(await call("read", { path: "MEMORY.md", offset: 1, limit: 1 }), undefined)
"""


def selftest(source, matcher, expect):
    plugin = generate(source, matcher)[EXTENSION]
    expect("Pi omits subagent hooks", "tools.agent_report" not in plugin)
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
