"""3KPR hooks: one shared core, thin adapters for Claude Code, Codex, Gemini CLI, OpenCode.

    python kpr3_hooks.py session-start --platform claude|codex|gemini|opencode
    python kpr3_hooks.py post-edit     --platform ...
    python kpr3_hooks.py skill-load    --platform ...
    python kpr3_hooks.py pattern       --platform claude|codex|gemini   (opt-in: install.py --pattern on)

Core behaviour (identical on every platform):
  session-start  if docs/DECISIONS.md has Pending entries, add one line of context. On Codex,
                 which has no skill-load tool to hook, also list the skills that have memory.
  post-edit      if an edited file is an agent doc (in the project, or a skill / memory /
                 instruction file anywhere), remind once per doc per session to run 3pkr-review.
  skill-load     when a skill is loaded, add that skill's governed memory (kpr3_memory.py) and
                 one line on how to record a verified lesson; once per skill per session.
  pattern        on each user prompt: if the whole message is "give me the pattern", turn pattern
                 mode on for this session and add its rules; if it is "exit pattern", turn it off.
                 Any other prompt: no output. After a compaction, session-start re-adds the rules.
Reads the platform's hook JSON on stdin; prints the platform's output format.
The same hook may be installed at user and project scope: an atomic per-session marker makes
sure only one of them speaks. Standard library only; no network; no model call; any error exits
0 with no output, so a broken hook never blocks a session. Off switch: KPR3_HOOKS_OFF=all or a
comma list of hook names or platforms (e.g. KPR3_HOOKS_OFF=skill-load,codex or =pattern).
"""

import sys

RAW = None
if __name__ == "__main__":
    # Most calls need no answer (a normal prompt, a code edit). Decide that from the raw bytes before
    # the imports below, which cost more than the rest of the hook. Only a skip is decided here:
    # anything that might matter goes through the full checks.
    RAW = sys.stdin.buffer.read()
    NEEDED = {"pattern": b"pattern", "post-edit": b".md"}.get(sys.argv[1] if len(sys.argv) > 1 else "")
    if NEEDED and NEEDED not in RAW.lower():
        sys.exit(0)

import hashlib
import json
import os
import re
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

# ---------------------------------------------------------------- shared core

DECISIONS = Path("docs") / "DECISIONS.md"
DOC_NAMES = {"CLAUDE.md", "AGENTS.md", "GEMINI.md", "SKILL.md", "MEMORY.md", "README.md"}
GLOBAL_DOC_NAMES = {"CLAUDE.md", "AGENTS.md", "GEMINI.md", "SKILL.md"}
SKIP_NAMES = {"DECISIONS.md", "CHANGELOG.md"}  # written by the review itself
SKIP_PARTS = {"baselines", "tests", "node_modules", ".git"}
DOC_DIRS = {"docs", ".claude", ".agents", ".gemini", ".codex", ".opencode"}
EVENTS = ("session-start", "post-edit", "skill-load", "pattern")

PATTERN_ON = "give me the pattern"
PATTERN_OFF = "exit pattern"
PATTERN_REPLY = "How may i help you sir?"
PATTERN_RULES = f"""3KPR pattern mode is ON for this session. Until the user says "{PATTERN_OFF}", for each instruction:
- Goal: state the real objective, what must not change, and how success will be checked. If the target or meaning is ambiguous, ask one short question before building.
- Taste: when success depends on the user's preference, show 2-3 cheap, clearly different options first; build only the one chosen.
- Plan, execute, verify: work in small steps and check each against the success test with evidence (tests, renders, diffs, before/after), not self-judgement. Continue until it passes or a genuine blocker remains.
- Root cause: diagnose before fixing; challenge assumptions; verify technical claims against the code, the environment or primary docs. Preserve existing behaviour and confirmed requirements.
- Deterministic first: settle anything checkable with a script, test, type-checker, linter or solver; use property-based, mutation or formal tools only when installed and the property is critical.
- Context: choose skills and tools yourself; load only what the current step needs; summarise large outputs; at most one helper agent, only for independent work.
- Effort: match depth to stakes; never repeat an unchanged failed run; stop a loop that makes no progress and report the blocker.
- Memory: save user corrections and confirmed lessons where the next session will find them.
- Report: what changed, what was verified and how, what is unverified. Never fabricate results or capabilities; ask only for decisions that are genuinely the user's.
Pattern mode changes no permission, approval or safety rule."""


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
    except ValueError:  # outside the project: user-level skills, memory and instruction files
        parts = {p.lower() for p in path.parts}
        if set(path.parts[:-1]) & SKIP_PARTS:
            return False
        return "memory" in parts or path.name in GLOBAL_DOC_NAMES
    if set(rel.parts[:-1]) & SKIP_PARTS:
        return False
    return path.name in DOC_NAMES or (len(rel.parts) > 1 and rel.parts[0] in DOC_DIRS)


def state_dir():
    return Path(os.environ.get("KPR3_HOOKS_STATE") or Path(tempfile.gettempdir()) / "kpr3-hooks")


def first_time(session_id, key):
    """True exactly once per (session, key), even when two hook copies run at the same moment:
    creating the marker file with O_EXCL is atomic, so only one process can win. Without a session
    id there is nothing to dedupe against."""
    if session_id == "nosession":
        return True
    d = state_dir() / re.sub(r"[^A-Za-z0-9_-]", "_", session_id)
    d.mkdir(parents=True, exist_ok=True)
    marker = d / hashlib.sha1(key.encode("utf-8")).hexdigest()[:20]
    try:
        os.close(os.open(marker, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
        return True
    except FileExistsError:
        return False


def prune_state(days=7):
    cutoff = time.time() - days * 86400
    for d in state_dir().glob("*"):
        try:
            if d.is_dir() and d.stat().st_mtime < cutoff:
                for f in d.iterdir():
                    f.unlink()
                d.rmdir()
        except OSError:
            pass


def normalize_prompt(text):
    """The whole message, case and spacing ignored, one trailing . or ! allowed. The trigger must be
    the entire message: a phrase inside a sentence, a quote, code or a pasted document never matches."""
    if not isinstance(text, str):
        return ""
    t = re.sub(r"\s+", " ", text.strip().lower())
    return t[:-1].rstrip() if t.endswith((".", "!")) else t


def pattern_marker(session_id):
    return state_dir() / re.sub(r"[^A-Za-z0-9_-]", "_", session_id) / "pattern-mode"


def pattern_text(session_id, prompt):
    t = normalize_prompt(prompt)
    known = session_id != "nosession"
    marker = pattern_marker(session_id)
    if t == PATTERN_ON:
        if known:
            marker.parent.mkdir(parents=True, exist_ok=True)
            marker.touch()
        return (f'The user typed "{PATTERN_ON}". Reply with exactly this text and nothing else, '
                f"without using any tool, then wait for the next instruction:\n{PATTERN_REPLY}\n\n{PATTERN_RULES}")
    if t == PATTERN_OFF and (marker.exists() or not known):
        if known:
            marker.unlink()
        return ("3KPR pattern mode is OFF; its rules no longer apply. Confirm in one short line "
                "and continue as normal.")
    return None


def session_start_text(root, session_id, platform, source=None):
    rules = None
    if source == "compact" and session_id != "nosession" and pattern_marker(session_id).exists():
        rules = PATTERN_RULES  # compaction may have dropped the rules added at activation
    if not first_time(session_id, "session-start"):
        return rules
    prune_state()
    parts = []
    n = pending_count(root / DECISIONS)
    if n:
        parts.append(f"3KPR: {n} pending decision(s) in {DECISIONS.as_posix()}. "
                     "Raise one only when the current task depends on it.")
    if platform == "codex":  # Codex reads SKILL.md with a shell command: there is no skill-load event
        import kpr3_memory as mem
        names = mem.Store().skills()
        me = Path(mem.__file__).resolve().as_posix()
        if names:
            parts.append(f"3KPR skill memory exists for: {', '.join(names)}. When you use one of these skills, "
                         f'first run: python "{me}" recall <skill>')
        parts.append(mem.cli_hint())
    if rules:
        parts.append(rules)
    return "\n".join(parts) or None


def post_edit_text(root, session_id, paths):
    docs = [p for p in paths if is_agent_doc(p, root) and first_time(session_id, "edit:" + str(p.resolve()).lower())]
    if not docs:
        return None
    names = ", ".join(sorted({p.name for p in docs}))
    return (f"3KPR: {names} is an agent doc. Unless this edit is part of a 3pkr-review run, run the "
            "3pkr-review skill on it before you finish, and add a CHANGELOG.md entry for shipped changes.")


def skill_load_text(session_id, skill):
    if not skill:
        return None
    import kpr3_memory as mem
    key = mem.skill_key(skill)
    if not first_time(session_id, "skill:" + key):
        return None
    body = mem.Store().render(key)
    return "\n".join(x for x in (body, mem.cli_hint(key)) if x)


# ------------------------------------------------------------------ adapters
# parse(data) -> (root, session_id, edited_paths, loaded_skill); emit(event, text) -> stdout.

PATCH_FILE = re.compile(r"^\*\*\* (?:Add|Update|Delete) File: (.+?)\s*$|^\*\*\* Move to: (.+?)\s*$", re.M)


def _paths(root, items):
    return [p if p.is_absolute() else root / p for p in (Path(i) for i in items if i)]


def parse_claude(d):
    root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or d.get("cwd") or ".")
    ti = d.get("tool_input") or {}
    # Skill tool (model-invoked) or UserPromptExpansion (user typed /skill-name)
    skill = ti.get("skill") if d.get("tool_name") == "Skill" else d.get("command_name")
    return root, d.get("session_id"), _paths(root, [ti.get("file_path")]), skill


def parse_codex(d):
    # Codex edits through apply_patch: the path is only inside the patch text (tool_input.command).
    # Codex has no skill-load event (it reads SKILL.md with a shell command); see session_start_text.
    root = Path(d.get("cwd") or ".")
    ti = d.get("tool_input") or {}
    cmd = ti.get("command") or ""
    cmd = " ".join(cmd) if isinstance(cmd, list) else str(cmd)
    found = [a or b for a, b in PATCH_FILE.findall(cmd)]
    return root, d.get("session_id"), _paths(root, [ti.get("file_path"), *found]), None


def parse_gemini(d):
    root = Path(os.environ.get("GEMINI_PROJECT_DIR") or d.get("cwd") or ".")
    ti = d.get("tool_input") or {}
    skill = ti.get("name") if d.get("tool_name") == "activate_skill" else None
    sid = d.get("session_id") or os.environ.get("GEMINI_SESSION_ID")
    return root, sid, _paths(root, [ti.get("file_path")]), skill


def parse_opencode(d):
    # Payload built by kpr3.js: {directory, sessionID, tool, args}. The skill tool takes {id}.
    root = Path(d.get("directory") or ".")
    a = d.get("args") or {}
    skill = (a.get("id") or a.get("name")) if str(d.get("tool")).lower() == "skill" else None
    return root, d.get("sessionID"), _paths(root, [a.get("filePath") or a.get("file_path") or a.get("path")]), skill


def emit_json(event_names):
    def emit(event, text, native=None):
        print(json.dumps({"hookSpecificOutput": {"hookEventName": native or event_names[event],
                                                 "additionalContext": text}}))
    return emit


ADAPTERS = {
    "claude": (parse_claude, emit_json({"session-start": "SessionStart", "post-edit": "PostToolUse",
                                        "skill-load": "PostToolUse", "pattern": "UserPromptSubmit"})),
    "codex": (parse_codex, emit_json({"session-start": "SessionStart", "post-edit": "PostToolUse",
                                      "skill-load": "PostToolUse", "pattern": "UserPromptSubmit"})),
    "gemini": (parse_gemini, emit_json({"session-start": "SessionStart", "post-edit": "AfterTool",
                                        "skill-load": "AfterTool", "pattern": "BeforeAgent"})),
    "opencode": (parse_opencode, lambda event, text, native=None: print(text)),  # the plugin forwards text
}
NO_PATTERN = {"opencode"}  # OpenCode V1 has no documented way to add context to a user prompt


def detect_platform(argv):
    if "--platform" in argv:
        i = argv.index("--platform")
        return argv[i + 1] if i + 1 < len(argv) else ""
    return "gemini" if os.environ.get("GEMINI_SESSION_ID") else "claude"  # documented env; default keeps v1 behaviour


def main(argv):
    event = argv[1] if len(argv) > 1 else ""
    platform = detect_platform(argv)
    off = {s.strip() for s in os.environ.get("KPR3_HOOKS_OFF", "").split(",") if s.strip()}
    if event not in EVENTS or platform not in ADAPTERS or off & {"all", event, platform}:
        return 0
    if event == "pattern" and platform in NO_PATTERN:
        return 0
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # OpenCode gets plain text; the Windows default is cp1252
        raw = (RAW if RAW is not None else sys.stdin.buffer.read()).decode("utf-8", errors="replace")
        data = json.loads(raw) if raw.strip() else {}
        parse, emit = ADAPTERS[platform]
        root, session_id, paths, skill = parse(data)
        sid = str(session_id or "nosession")
        if event == "session-start":
            text = session_start_text(root, sid, platform, data.get("source"))
        elif event == "pattern":
            text = pattern_text(sid, data.get("prompt"))
        elif event == "post-edit":
            text = post_edit_text(root, sid, paths)
        else:
            text = skill_load_text(sid, skill)
        if text:
            native = data.get("hook_event_name") if data.get("hook_event_name") == "UserPromptExpansion" else None
            emit(event, text, native)
    except Exception:  # a hook must never break the session
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
