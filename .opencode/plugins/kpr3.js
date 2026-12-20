// 3KPR adapter for OpenCode (V1 plugin API, @opencode-ai/plugin 1.x).
// Forwards edit/write results (post-edit) and skill loads (skill-load) to the shared core
// (.kpr3/kpr3_hooks.py in the project, else ~/.kpr3/kpr3_hooks.py) and appends its text to the
// tool output. Never throws: on any error it does nothing.
// UNVERIFIED on a live OpenCode: the args field name for the edited path and whether text
// appended to output.output reaches the model are not documented. The skill tool's {id} is.
import { spawnSync } from "node:child_process";
import { existsSync } from "node:fs";
import os from "node:os";
import path from "node:path";

const EDIT_TOOLS = new Set(["edit", "write", "patch", "multiedit"]);
const PY = process.platform === "win32" ? "python" : "python3";

export function corePath(directory) {
  const local = path.join(directory, ".kpr3", "kpr3_hooks.py");
  return existsSync(local) ? local : path.join(os.homedir(), ".kpr3", "kpr3_hooks.py");
}

export function runCore(directory, payload, event = "post-edit") {
  if ((process.env.KPR3_HOOKS_OFF || "").split(",").some((s) => ["all", "opencode", event].includes(s.trim()))) return "";
  const r = spawnSync(PY, [corePath(directory), event, "--platform", "opencode"], {
    input: JSON.stringify({ directory, ...payload }), encoding: "utf8", timeout: 10000,
  });
  return r.status === 0 && r.stdout ? r.stdout.trim() : "";
}

export const Kpr3Plugin = async ({ directory }) => ({
  "tool.execute.after": async (input, output) => {
    try {
      const tool = String(input.tool).toLowerCase();
      const event = EDIT_TOOLS.has(tool) ? "post-edit" : tool === "skill" ? "skill-load" : null;
      if (!event) return;
      const text = runCore(directory, { sessionID: input.sessionID, tool: input.tool, args: input.args }, event);
      if (text && output && typeof output.output === "string") output.output += `\n\n${text}`;
    } catch {
      /* a hook must never break the session */
    }
  },
});
