# Platforms: Claude Code, Codex, Gemini CLI, OpenCode

One shared core, thin adapters. Facts checked 2026-12-20/21 against each platform's official docs (sources at the end) and, where installed, the live CLI: Claude Code 2.1.347, Codex CLI 0.171.0, Gemini CLI 0.72.0; OpenCode not installed.

## What is shared, what is per platform

| Part | Single source | Per-platform form |
|---|---|---|
| Rules | [`AGENTS.md`](../AGENTS.md) | Codex and OpenCode read it directly; `CLAUDE.md` and `GEMINI.md` import it (`@AGENTS.md`) and add 2-3 platform lines |
| Review skill | `.claude/skills/3pkr-review/` in this repo | project: identical copy in `.agents/skills/` for Codex and Gemini; user scope: real folder in `~/.agents/skills/`, link from `~/.claude/skills/`. `install.py --check` fails on drift |
| Hook logic | [`.kpr3/kpr3_hooks.py`](../.kpr3/kpr3_hooks.py) (core + 4 adapters, stdlib Python) | `.claude/settings.json`, `.codex/hooks.json`, `.gemini/settings.json`, `.opencode/plugins/kpr3.js` (project), or the same files under your home folder (user scope) |
| Skill memory | [`.kpr3/kpr3_memory.py`](../.kpr3/kpr3_memory.py); store `~/.kpr3/memory/<skill>.jsonl` | one store for every platform; each platform's skill-load event shows it (Codex: listed at session start) |

Skill routing is each platform's own: all four pick a skill from its `description`. 3KPR adds no router, no per-prompt hook and no extra model call; it keeps descriptions specific and states each skill's boundary (`scripts/global_skills.py check` flags descriptions that claim priority over other skills).

## Compatibility matrix

**PASS** executed and verified · **FAIL** executed, did not meet the criterion · **PARTIAL** part works, part unsupported · **MOCKED** tested with documented payloads, not a live CLI · **UNVERIFIED** runtime or access unavailable.

| Test | Claude Code | Codex | Gemini CLI | OpenCode |
|---|---|---|---|---|
| Skill discovery | PASS (live skill list, also through a junction) | PASS (live, V2) | UNVERIFIED (account blocked, see below) | UNVERIFIED (not installed) |
| Explicit invocation | PASS (`/3pkr-review`; eval prompts name the skill) | PASS (eval `normal`, V2) | UNVERIFIED | UNVERIFIED |
| Routing without naming the skill | PASS (eval `implicit`, see [`V3.md`](V3.md)) | PASS 21/21 (V2) | UNVERIFIED | UNVERIFIED |
| Review workflow (fixture, graded) | PASS 21/21 (V3, eval isolated from user settings) | PASS 21/21 (V2); V3 UNVERIFIED: workspace out of credits | UNVERIFIED | UNVERIFIED |
| Instruction file loads shared rules | PASS (live: quoted an `AGENTS.md`-only line via `@AGENTS.md`, no tools) | documented (`AGENTS.md`); not separately probed | documented (`@file` import); UNVERIFIED live | documented (`AGENTS.md`); UNVERIFIED |
| Session-start hook | PASS (live) | MOCKED; live run blocked by hook trust | PARTIAL: CLI loaded and listed the hooks; model call blocked | not implemented (no documented V1 context hook) |
| After-edit hook | PASS (live; this repo has the project and user hooks installed and showed one message per doc) | MOCKED (`apply_patch` patch text parsed) | PARTIAL (as above) | MOCKED (plugin run under Node) |
| Skill-load hook (memory) | PASS (live: memory shown on `Skill` load; a user correction recorded through `kpr3_memory.py`). Typed `/skill` via `UserPromptExpansion`: MOCKED | not hooked by design (session-start lists skills with memory): MOCKED | MOCKED (`activate_skill`, arg `name`, from the installed CLI's source) | MOCKED (`skill` tool, arg `id`, from docs) |
| User-scope install, config preservation, no duplicates, uninstall | PASS (live on this machine + unit tests) | PASS (written; trust pending) | PASS (written) | skipped: not installed |
| Failure recovery (bad stdin, missing target) | PASS | PASS (unit) | PASS (unit) | PASS (unit) |
| Pattern mode (prompt hook) | PASS (live, below) | MOCKED (`UserPromptSubmit` found in the installed 0.171.0 binary; payload field `prompt` assumed); live run blocked by credits and hook trust | MOCKED (`BeforeAgent`, input `prompt`, output `hookSpecificOutput.additionalContext`, from the installed 0.72.0 bundle) | not supported: V1 plugins have no documented way to add context to a user prompt |
| Token overhead | measured, below | measured V2 (session start 21,202 input tokens) | UNVERIFIED | UNVERIFIED |
| Prompt caching | automatic; ~95% cache reads per eval run | automatic; `cached_input_tokens` reported | not available with Google-account login (docs) | provider-dependent; UNVERIFIED |

**Blockers found:**
- **Codex credits (2026-12-20).** `codex exec` now returns "Your workspace is out of credits", so no V3 run reached Codex. V2 results stand; `tests/run_eval.py` now records such a run as UNVERIFIED with the CLI's message instead of grading an empty folder.
- **Codex hook trust.** Codex runs a non-managed hook only after you trust its exact definition (`/hooks` in the Codex TUI). `codex exec --trust` would save trust persistently, and `--dangerously-bypass-hook-trust` skips the review; neither was used. To enable: open Codex, run `/hooks`, review and trust the `kpr3` hooks (project and user).
- **Codex Windows sandbox.** Files Codex writes in `workspace-write` mode belong to its sandbox identity; your own account cannot read them afterwards. `tests/run_eval.py` reads and cleans them through `codex sandbox` (no model call).
- **Gemini account.** This machine's Google login returned "This client is no longer supported for Gemini Code Assist for individuals" (Gemini CLI was replaced by Antigravity CLI for unpaid and Google One users on 2026-06-18). Gemini needs a supported account (API key or Vertex) to run.
- **OpenCode** is mid-migration from plugin API V1 to V2 ("V1 plugin implementations do not run in V2"). The adapter targets V1 (`@opencode-ai/plugin` 1.19.6). Its edited-path field and whether appended tool output reaches the model are undocumented. Same-ID skills in `.claude/skills` and `.agents/skills` are not a duplicate: OpenCode loads the one registered later (`.agents`).

## Logical events → native events

| Logical event | Claude Code | Codex | Gemini CLI | OpenCode |
|---|---|---|---|---|
| session.start | `SessionStart` | `SessionStart` (trust-gated); also lists skills with memory | `SessionStart` | none used |
| file.changed (agent doc) | `PostToolUse` `Edit\|Write\|MultiEdit` | `PostToolUse` `apply_patch` (path parsed from patch text) | `AfterTool` `write_file\|replace` | `tool.execute.after` (edit, write, patch, multiedit) |
| skill.loaded | `PostToolUse` `Skill` (`tool_input.skill`); `UserPromptExpansion` (`command_name`) for typed `/skill` | none: Codex reads `SKILL.md` with its shell tool; hooking every shell command would cost ~400 ms each | `AfterTool` `activate_skill` (`tool_input.name`) | `tool.execute.after` `skill` (`args.id`) |
| knowledge.learned | agent runs `kpr3_memory.py learn` when a run proves a fact (prompted by the skill-load line) | same | same | same |
| request.received, intent.detected, skill.selected | native skill routing; no hook (a per-prompt hook would add tokens to every turn) | same | same | same |
| prompt.submitted (pattern mode, opt-in) | `UserPromptSubmit` (`prompt`) | `UserPromptSubmit` (`prompt`) | `BeforeAgent` (`prompt`) | none |
| validation.required, regression.detected | scripts: `tests/run_eval.py`, `tests/bench.py`, unit tests, CI | same | same | same |
| task.completed | skill: `3pkr-review` writes `DECISIONS.md`; `AGENTS.md` requires a `CHANGELOG.md` entry | same | same | same |

Each hook: stdlib Python, no network, no model call, 10 s timeout, never blocks; each message at most once per session (an atomic marker file, so a user-scope and a project-scope copy never both speak); off switch `KPR3_HOOKS_OFF=all|session-start|post-edit|skill-load|pattern|claude|codex|gemini|opencode`. Gemini's timeout is in milliseconds (10000), the others' in seconds.

## Install, check, upgrade, remove

```bash
python scripts/install.py <project> --platform claude            # default; or codex,gemini,opencode or all
python scripts/install.py <project> --check --platform all        # versions, hooks registered once, skill copies in sync
python scripts/install.py --scope user --platform all             # every project; skips CLIs that are not installed
python scripts/install.py --scope user --check --platform all
python scripts/install.py <project> --uninstall --platform codex   # removes only 3KPR entries
```

Project scope writes project files only. User scope writes `~/.kpr3/` and the three user hook files, merging with what is there. Existing settings are backed up to `<file>.kpr3.bak` and written atomically; invalid JSON is refused. Uninstall never removes `~/.kpr3/memory/` or `~/.kpr3/backups/`. **Rollback:** `--uninstall`, or restore the `.kpr3.bak` file, or `git checkout -- <file>` (project).

A personal skill wins over a project skill of the same name in Claude Code ("personal over project"), so with a user-scope install the review skill in this repo is shadowed in interactive sessions until you re-run `install.py --scope user`. `tests/run_eval.py` is not affected: it runs Claude with `--setting-sources project,local`, and refuses a Codex or Gemini run when the user-level copy differs from the candidate.

**Python interpreter:** the installer writes the first name that really runs Python 3: `python`, then `py -3`, then `python3` on Windows (skipping the Microsoft Store stub); `python3`, then `python` on macOS/Linux. Codex configs carry both (`command: python3 …`, `commandWindows: python …`). Windows: PASS (this machine). Linux and macOS: UNVERIFIED locally; `.github/workflows/tests.yml` runs the tests on all three once pushed.

**`-S` in the Claude Code hook command** skips Python's site-packages, which the hooks never import; it is about half of Python's start-up on Windows. Codex and Gemini commands are unchanged, because Codex asks the user to trust a hook again when its command changes.

## Pattern mode

An optional session mode, turned on by a prompt hook that `install.py ... --pattern on` adds (`--pattern off` removes it; a re-install without the flag keeps the current setting; `--check` accepts either).

- **On:** your whole message is `give me the pattern` (case, spacing and one trailing `.`/`!` ignored). The hook marks the session and adds the reply `How may i help you sir?` plus the mode's rules: state the goal and success test first (one short question if the target is ambiguous); show 2-3 cheap options before building anything that depends on the user's taste; plan, execute and verify each step with evidence; root cause before fixes and preserve behaviour; deterministic checks before model judgement; load only the context a step needs; effort matched to stakes, no repeated failed runs; save confirmed lessons; report what is verified and what is not; no change to permissions.
- **No false positives by construction:** anything else (the phrase inside a sentence, a quote, a code block, a heading, a file the agent reads) never matches. Mid-mode prompts get no added text.
- **Off:** your whole message is `exit pattern`, or the session ends (state is keyed by session id; old markers are pruned after 7 days). After a compaction, Claude Code and Codex get the rules again at session start (unit-tested with a mocked `compact` payload, not observed live).
- **Why a hook and not a skill or instruction line:** a deterministic exact match, zero tokens until it fires, and no rule text in every session's context. No new skill, no new dependency.

Measured live on Claude Code 2.1.347 (`claude -p`, `--setting-sources project,local`, a scratch project installed with `--pattern on`): `give me the pattern` → `How may i help you sir?` (1 turn, no tool); next prompt answered "I'm in 3KPR pattern mode…"; `exit pattern` → off, and the following "Is pattern mode on now?" → "No."; a prompt quoting the phrase inside a sentence → normal reply. Context: activation turn 45,952 vs 45,604 tokens for a plain prompt (~350 tokens, once, with the first rules; the current rules are ~400 tokens, estimated from their length, not re-measured); a non-matching prompt gets no hook text (its +18 tokens over the plain prompt is its own longer text). Hook runtime on every prompt while installed: see Measured costs below. Not tested: whether the rules measurably change task outcomes.

## Measured costs (this machine)

| Measure | Value | How |
|---|---|---|
| Claude Code context before your first word, empty folder | V2 63,297 → V3 63,304 tokens | `tests/bench.py startup`, 2 runs each, identical |
| Same, this repo (plugins off for this project) | V2 55,589 → V3 55,580 | `tests/bench.py startup --cwd .` |
| 3KPR hook context | ~25 tokens at session start (only with pending decisions); ~45 per agent doc, once per session; skill load ~60 tokens plus the skill's memory (capped at 1,200 characters), once per skill per session | measured output length |
| 3KPR hook runtime, Claude Code | prompt or code edit (nothing to say): 248-251 → 86-89 ms; skill load: 250 → 197 ms (V3.1 → V3.2). Bare `python -c pass` on the same machine: 149-171 ms | median of 12 runs each, 2026-12-22. Codex and Gemini CLI keep the old command (no `-S`): 158-159 ms, 231 ms |
| One review run (fixture) | ~97 s, ~0.94 M input tokens over 21 turns, ~95% cache reads (V3, isolated); V2 1.0-1.5 M over 23-28 turns with user settings | `tests/run_eval.py` |

Sources: code.claude.com/docs/en/hooks, /skills, /headless, /agent-sdk/overview · learn.chatgpt.com/docs/hooks, /build-skills, /agent-configuration/agents-md, /non-interactive-mode (formerly developers.openai.com/codex) · geminicli.com/docs/hooks/reference, /cli/skills, /cli/gemini-md, /cli/trusted-folders, /cli/token-caching; Gemini CLI 0.72.0 bundle (`activate_skill`, `SKILL_PARAM_NAME = "name"`) · opencode.ai/docs/en/plugins, /skills, /config, /en/rules (V1), opencode.ai/docs/build/plugins/migrate-v1 (V2).
