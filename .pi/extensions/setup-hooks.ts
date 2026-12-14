import { execFileSync, spawnSync } from "node:child_process"
import { homedir } from "node:os"
import { resolve } from "node:path"

const hooks = [
  {
    "event": "session_start",
    "command": "python -m tools.progress status",
    "timeout": 30,
    "matcher": ".*"
  },
  {
    "event": "session_start",
    "command": "python -m tools.memory_index show",
    "timeout": 30,
    "matcher": ".*"
  },
  {
    "event": "pre_tool_use",
    "matcher": ".*",
    "command": "python -m tools.timing start",
    "timeout": 10
  },
  {
    "event": "post_tool_use",
    "matcher": ".*",
    "command": "python -m tools.timing end",
    "timeout": 10
  },
  {
    "event": "pre_tool_use",
    "matcher": "edit|write",
    "command": "python -m tools.pre_write",
    "timeout": 30
  },
  {
    "event": "pre_tool_use",
    "matcher": "bash",
    "command": "python -m tools.agent_guard bash",
    "timeout": 30
  },
  {
    "event": "pre_tool_use",
    "matcher": "edit|write",
    "command": "python -m tools.agent_guard edit",
    "timeout": 30
  },
  {
    "event": "post_tool_use",
    "matcher": "edit|write",
    "command": "python -m tools.post_write",
    "timeout": 300
  },
  {
    "event": "post_tool_use",
    "matcher": "read",
    "command": "python -m tools.audit record",
    "timeout": 10
  }
]
const localModel = "strata/qwen4-35b-a3b-custom-qwen4-abliterated-iq3-xxs"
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
    if (event.toolName === "bash" && new RegExp("--answer[\\s=]|SETUP_TOOL_COMMIT|\\bimport tools\\b|\\bfrom tools[. ]").test(event.input.command)) {
      if (!ctx.hasUI || !await ctx.ui.confirm("Allow command?", event.input.command)) {
        return { block: true, reason: "This command passes an answer of the user or reaches a guarded write. The user approves it." }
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
