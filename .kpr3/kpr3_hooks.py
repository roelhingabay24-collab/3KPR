"""3KPR hooks: one shared core, thin adapters for Claude Code, Codex, Gemini CLI, OpenCode.

    python kpr3_hooks.py session-start --platform claude|codex|gemini|opencode
    python kpr3_hooks.py post-edit     --platform claude|codex|gemini|opencode

Core behaviour (identical on every platform):
  session-start  if docs/DECISIONS.md has Pending entries, add one line of context.
  post-edit      if an edited file is an agent doc, remind once per doc per session
                 to run the 3pkr-review skill.
Reads the platform's hook JSON on stdin; prints the platform's output format.
Standard library only; no network; any error exits 0 with no output, so a broken
hook never blocks a session. Off switch: KPR3_HOOKS_OFF=all or a comma list of
hook names or platforms (e.g. KPR3_HOOKS_OFF=post-edit,codex).
"""

import json
import os
import re
import sys
import tempfile
from pathlib import Path

# ---------------------------------------------------------------- shared core

DECISIONS = Path("docs") / "DECISIONS.md"
DOC_NAMES = {"CLAUDE.md", "AGENTS.md", "GEMINI.md", "SKILL.md", "MEMORY.md", "README.md"}
SKIP_NAMES = {"DECISIONS.md", "CHANGELOG.md"}  # written by the review itself
SKIP_PARTS = {"baselines", "tests", "node_modules", ".git"}
DOC_DIRS = {"docs", ".claude", ".agents", ".gemini", ".codex", ".opencode"}


def pending_count(path):
    if not path.exists():
        return 0
    section, count = None, 0
    for line in path.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^##\s+(.*)", line)
        if m:
            section = m.group(1).strip().lower()
        elif section == "pending" and line.startswith("- "):
            count += 1
    return count


def is_agent_doc(path, root):
    if path.suffix.lower() != ".md" or path.name in SKIP_NAMES:
        return False
    try:
        rel = path.resolve().relative_to(root.resolve())
    except ValueError:  # outside the project: only an agent's memory folder counts
        return "memory" in {p.lower() for p in path.parts} and not set(path.parts[:-1]) & SKIP_PARTS
    if set(rel.parts[:-1]) & SKIP_PARTS:
        return False
    return path.name in DOC_NAMES or (len(rel.parts) > 1 and rel.parts[0] in DOC_DIRS)


def first_time(session_id, key):
    """True the first time `key` is seen in this session. State is per session, in the temp dir."""
    state = Path(tempfile.gettempdir()) / "kpr3-hooks" / (re.sub(r"[^A-Za-z0-9_-]", "_", session_id) + ".json")
    seen = set(json.loads(state.read_text(encoding="utf-8"))) if state.exists() else set()
    if key in seen:
        return False
    seen.add(key)
    state.parent.mkdir(parents=True, exist_ok=True)
    tmp = state.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(sorted(seen)), encoding="utf-8")
    os.replace(tmp, state)  # atomic: two agents writing at once cannot corrupt it
    return True


def session_start_text(root):
    n = pending_count(root / DECISIONS)
    return (f"3KPR: {n} pending decision(s) in {DECISIONS.as_posix()}. "
            "Raise one only when the current task depends on it.") if n else None


def post_edit_text(root, session_id, paths):
    docs = [p for p in paths if is_agent_doc(p, root) and first_time(session_id, str(p.resolve()).lower())]
    if not docs:
        return None
    names = ", ".join(sorted({p.name for p in docs}))
    return (f"3KPR: {names} is an agent doc. Unless this edit is part of a 3pkr-review run, run the "
            "3pkr-review skill on it before you finish, and add a CHANGELOG.md entry for shipped changes.")


# ------------------------------------------------------------------ adapters
# Each adapter: parse(data) -> (root, session_id, edited_paths); emit(event, text) -> stdout.

PATCH_FILE = re.compile(r"^\*\*\* (?:Add|Update|Delete) File: (.+?)\s*$|^\*\*\* Move to: (.+?)\s*$", re.M)


def _paths(root, items):
    return [p if p.is_absolute() else root / p for p in (Path(i) for i in items if i)]


def parse_claude(d):
    root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or d.get("cwd") or ".")
    ti = d.get("tool_input") or {}
    return root, d.get("session_id"), _paths(root, [ti.get("file_path")])


def parse_codex(d):
    # Codex edits through apply_patch: the path is only inside the patch text (tool_input.command).
    root = Path(d.get("cwd") or ".")
    ti = d.get("tool_input") or {}
    cmd = ti.get("command") or ""
    cmd = " ".join(cmd) if isinstance(cmd, list) else str(cmd)
    found = [a or b for a, b in PATCH_FILE.findall(cmd)]
    return root, d.get("session_id"), _paths(root, [ti.get("file_path"), *found])


def parse_gemini(d):
    root = Path(os.environ.get("GEMINI_PROJECT_DIR") or d.get("cwd") or ".")
    ti = d.get("tool_input") or {}
    return root, d.get("session_id") or os.environ.get("GEMINI_SESSION_ID"), _paths(root, [ti.get("file_path")])


def parse_opencode(d):
    # Payload built by .opencode/plugins/kpr3.js: {directory, sessionID, tool, args}.
    root = Path(d.get("directory") or ".")
    a = d.get("args") or {}
    return root, d.get("sessionID"), _paths(root, [a.get("filePath") or a.get("file_path") or a.get("path")])


def emit_json(event_names):
    def emit(event, text):
        print(json.dumps({"hookSpecificOutput": {"hookEventName": event_names[event], "additionalContext": text}}))
    return emit


ADAPTERS = {
    "claude": (parse_claude, emit_json({"session-start": "SessionStart", "post-edit": "PostToolUse"})),
    "codex": (parse_codex, emit_json({"session-start": "SessionStart", "post-edit": "PostToolUse"})),
    "gemini": (parse_gemini, emit_json({"session-start": "SessionStart", "post-edit": "AfterTool"})),
    "opencode": (parse_opencode, lambda event, text: print(text)),  # the plugin forwards plain text
}


def detect_platform(argv):
    if "--platform" in argv:
        i = argv.index("--platform")
        return argv[i + 1] if i + 1 < len(argv) else ""
    return "gemini" if os.environ.get("GEMINI_SESSION_ID") else "claude"  # documented env; default keeps v1 behaviour


def main(argv):
    event = argv[1] if len(argv) > 1 else ""
    platform = detect_platform(argv)
    off = {s.strip() for s in os.environ.get("KPR3_HOOKS_OFF", "").split(",") if s.strip()}
    if event not in ("session-start", "post-edit") or platform not in ADAPTERS or off & {"all", event, platform}:
        return 0
    try:
        raw = sys.stdin.read()
        data = json.loads(raw) if raw.strip() else {}
        parse, emit = ADAPTERS[platform]
        root, session_id, paths = parse(data)
        text = (session_start_text(root) if event == "session-start"
                else post_edit_text(root, str(session_id or "nosession"), paths))
        if text:
            emit(event, text)
    except Exception:  # a hook must never break the session
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
