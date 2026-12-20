// 3KPR adapter for OpenCode (V1 plugin API, @opencode-ai/plugin 1.x).
// Forwards edit/write tool results to the shared core (.kpr3/kpr3_hooks.py) and
// appends its reminder to the tool output. Never throws: on any error it does nothing.
// UNVERIFIED on a live OpenCode: the args field name for the edited path and whether
// text appended to output.output reaches the model are not documented.
import { spawnSync } from "node:child_process";
import path from "node:path";

const EDIT_TOOLS = new Set(["edit", "write", "patch", "multiedit"]);
const PY = process.platform === "win32" ? "python" : "python3";

export function runCore(directory, payload, event = "post-edit") {
  if ((process.env.KPR3_HOOKS_OFF || "").split(",").some((s) => ["all", "opencode", event].includes(s.trim()))) return "";
  const script = path.join(directory, ".kpr3", "kpr3_hooks.py");
  const r = spawnSync(PY, [script, event, "--platform", "opencode"], {
    input: JSON.stringify({ directory, ...payload }), encoding: "utf8", timeout: 10000,
  });
  return r.status === 0 && r.stdout ? r.stdout.trim() : "";
}

export const Kpr3Plugin = async ({ directory }) => ({
  "tool.execute.after": async (input, output) => {
    try {
      if (!EDIT_TOOLS.has(String(input.tool).toLowerCase())) return;
      const text = runCore(directory, { sessionID: input.sessionID, tool: input.tool, args: input.args });
      if (text && output && typeof output.output === "string") output.output += `\n\n${text}`;
    } catch {
      /* a hook must never break the session */
    }
  },
});
