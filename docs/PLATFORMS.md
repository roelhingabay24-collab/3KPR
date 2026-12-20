# Platforms: Claude Code, Codex, Gemini CLI, OpenCode

One shared core, thin adapters. Facts checked 2026-12-20 against each platform's official docs (sources at the end) and, where installed, the live CLI: Claude Code 2.1.347, Codex CLI 0.171.0, Gemini CLI 0.72.0; OpenCode not installed.

## What is shared, what is per platform

| Part | Single source | Per-platform form |
|---|---|---|
| Rules | [`AGENTS.md`](../AGENTS.md) | Codex and OpenCode read it directly; `CLAUDE.md` and `GEMINI.md` import it (`@AGENTS.md`) and add 2-3 platform lines |
| Review skill | `.claude/skills/3pkr-review/` | identical copy in `.agents/skills/` for Codex and Gemini; OpenCode reads either. `install.py --check` fails on drift |
| Hook logic | [`.kpr3/kpr3_hooks.py`](../.kpr3/kpr3_hooks.py) (core + 4 adapters, stdlib Python) | `.claude/settings.json`, `.codex/hooks.json`, `.gemini/settings.json`, `.opencode/plugins/kpr3.js` |

Skill routing is each platform's own: all four pick a skill from its `description`. 3KPR adds no router, no per-prompt hook and no extra model call; it keeps the skill's description specific and states its boundary with `writing-for-agents`.

## Compatibility matrix

**PASS** executed and verified · **FAIL** executed, did not meet the criterion · **PARTIAL** part works, part unsupported · **MOCKED** tested with documented payloads, not a live CLI · **UNVERIFIED** runtime or access unavailable.

| Test | Claude Code | Codex | Gemini CLI | OpenCode |
|---|---|---|---|---|
| Skill discovery | PASS (live skill list) | PASS (live: `codex exec` listed `3pkr-review` from `.agents/skills`) | UNVERIFIED (account blocked, see below) | UNVERIFIED (not installed) |
| Explicit invocation | PASS (`/3pkr-review`; eval prompts name the skill) | PASS (eval `normal`) | UNVERIFIED | UNVERIFIED |
| Routing without naming the skill | PASS, 3/3 runs 21/21 (eval `implicit`) | PASS 21/21 (1 run; an earlier run on the previous marker wording scored 20/21) | UNVERIFIED | UNVERIFIED |
| Review workflow (fixture, graded) | PASS: 6 runs 21/21 since the answer-key fix (4 on the previous marker wording, 2 on the current) | PASS 21/21 (current wording; also 21/21 on the previous one). One earlier run hit a sandbox-export error in the runner, not the skill | UNVERIFIED | UNVERIFIED |
| Instruction file loads shared rules | PASS (live: quoted an `AGENTS.md`-only line via `@AGENTS.md`, no tools) | documented (`AGENTS.md`); not separately probed | documented (`@file` import); UNVERIFIED live | documented (`AGENTS.md`); UNVERIFIED |
| Session-start hook | PASS (live) | MOCKED; live run blocked by hook trust | PARTIAL: CLI loaded and listed both hooks; model call blocked | not implemented (no documented V1 context hook) |
| After-edit hook | PASS (live: fired on every agent-doc edit this session) | MOCKED (`apply_patch` patch text parsed) | PARTIAL (as above) | MOCKED (plugin run under Node) |
| Config preservation, no duplicates, uninstall | PASS (unit tests, all 4 config formats) | PASS | PASS | PASS |
| Failure recovery (bad stdin, missing target) | PASS | PASS (unit) | PASS (unit) | PASS (unit) |
| Token overhead | measured, below | measured (session start 21,202 input tokens) | UNVERIFIED | UNVERIFIED |
| Prompt caching | automatic; observed ~95% cache reads per eval run | automatic; `cached_input_tokens` reported | not available with Google-account login (docs) | provider-dependent; UNVERIFIED |

**Blockers found:**
- **Codex hook trust.** Codex runs a project hook only after you trust its exact definition (`/hooks` in the Codex TUI). `codex exec --trust` would "save trust for this project and future chats" (persistently), and `--dangerously-bypass-hook-trust` skips the review; neither was used. To enable: open Codex in the project, run `/hooks`, review and trust the two `kpr3` hooks.
- **Codex Windows sandbox.** Files Codex writes in `workspace-write` mode belong to its sandbox identity; your own account cannot read them afterwards. `tests/run_eval.py` reads and cleans them through `codex sandbox` (no model call).
- **Gemini account.** This machine's Google login returned "This client is no longer supported for Gemini Code Assist for individuals" (Gemini CLI was replaced by Antigravity CLI for unpaid and Google One users on 2026-06-18). Gemini needs a supported account (API key or Vertex) to run.
- **OpenCode** is mid-migration from plugin API V1 to V2 ("V1 plugin implementations do not run in V2"). The adapter targets V1 (`@opencode-ai/plugin` 1.19.6, the current npm line). Its edited-path field and whether appended tool output reaches the model are undocumented.
- **OpenCode duplicate skill.** OpenCode scans `.claude/skills` and `.agents/skills`, so it sees two identical copies of `3pkr-review` in this repo. The installer avoids a third copy; in other projects install only one of `claude` or `codex/gemini` if you use OpenCode alone.

## Logical events → native events

| Logical event | Claude Code | Codex | Gemini CLI | OpenCode |
|---|---|---|---|---|
| session.start | `SessionStart` (native) | `SessionStart` (native, trust-gated) | `SessionStart` (native) | none used |
| file.changed (agent doc) | `PostToolUse` `Edit\|Write\|MultiEdit` | `PostToolUse` `apply_patch` (path parsed from patch text) | `AfterTool` `write_file\|replace` | `tool.execute.after` plugin |
| request.received, intent.detected, skill.selected | native skill routing; no hook (a per-prompt hook would add tokens to every turn) | same | same | same |
| reference.required, execution.before/after | instructions (`AGENTS.md` Evidence) | same | same | same |
| validation.required, regression.detected | scripts: `tests/run_eval.py`, unit tests, CI | same | same | same |
| task.completed | skill: `3pkr-review` writes `DECISIONS.md`; `AGENTS.md` requires a `CHANGELOG.md` entry | same | same | same |
| session.compacted | not used: the rules re-load from instruction files | not used | not used | not used |

Each hook: stdlib Python, no network, 10 s timeout, never blocks; off switch `KPR3_HOOKS_OFF=all|session-start|post-edit|claude|codex|gemini|opencode`. Gemini's timeout is in milliseconds (10000), the others' in seconds.

## Install, check, upgrade, remove

```bash
python scripts/install.py <project> --platform claude            # default; or codex,gemini,opencode or all
python scripts/install.py <project> --check --platform all        # versions, hooks registered once, skill copies in sync
python scripts/install.py <project> --platform all                # upgrade: re-run after pulling 3KPR
python scripts/install.py <project> --uninstall --platform codex   # removes only 3KPR entries; shared skill copy kept while another platform uses it
```

Project files only, never user or global settings. Existing settings are backed up to `<file>.kpr3.bak` (git-ignored) and written atomically; invalid JSON is refused. **Rollback:** `--uninstall`, or restore the `.kpr3.bak` file, or `git checkout -- <file>`.

**Python interpreter:** the installer writes the first name that really runs Python 3: `python`, then `py -3`, then `python3` on Windows (skipping the Microsoft Store stub); `python3`, then `python` on macOS/Linux. Codex configs carry both (`command: python3 …`, `commandWindows: python …`). Configs are written for the OS you install on: after cloning on another OS, re-run the installer. Windows: PASS (this machine). Linux and macOS: UNVERIFIED locally (no runtime here); `.github/workflows/tests.yml` runs the tests on all three once pushed.

## Measured costs (this machine, 2026-12-20)

| Measure | Value | How |
|---|---|---|
| Claude Code context before your first word, this repo | 59,437 tokens (plugins on) → 55,401 (plugins off for this project) | `claude -p` usage, 2 runs each, identical |
| Same, user settings excluded | 45,462 tokens | `--setting-sources project` |
| All installed skill descriptions | ~4,400 tokens/session (estimate, chars/4) | `scripts/skill_audit.py` |
| 3KPR hook context | ~25 tokens at session start (only with pending decisions); ~45 per agent doc, once per session | measured output length |
| 3KPR hook runtime | ~320-390 ms median, mostly Python start-up | 15-20 timed runs; `python -I -S` gave no significant gain, not adopted |
| One review run (fixture) | 96-159 s; ~1.0-1.5 M input tokens summed over 23-28 turns, ~95% cache reads | `tests/run_eval.py` |

Sources: code.claude.com/docs/en/hooks, /skills, /headless, /agent-sdk/overview · learn.chatgpt.com/docs/hooks, /build-skills, /agent-configuration/agents-md, /non-interactive-mode (formerly developers.openai.com/codex) · geminicli.com/docs/hooks/reference, /cli/skills, /cli/gemini-md, /cli/trusted-folders, /cli/token-caching · opencode.ai/docs/en/plugins, /en/skills, /en/rules (V1), opencode.ai/docs/build/plugins/migrate-v1 (V2).
