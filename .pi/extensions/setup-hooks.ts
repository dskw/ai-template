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
    "event": "pre_tool_use",
    "matcher": "read",
    "command": "python -m tools.wiki_write read",
    "timeout": 30
  },
  {
    "event": "post_tool_use",
    "matcher": "read",
    "command": "python -m tools.audit record",
    "timeout": 10
  }
]
const localModel = "strata/qwen4-35b-a3b-custom-qwen4-abliterated-iq3-xxs"
const endpoint = "http://127.0.0.1:8080" + "/v1"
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
