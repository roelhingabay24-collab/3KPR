# Changelog

All notable changes to this project are recorded here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added (V3.3, `docs/V3_3.md`)

- `prove-it-saved` skill: attacks a test copy of an app (simultaneous saves, killed saves, difficult text, a damaged file) and compares acknowledged saves with what a read finds. `tests/test_prove.py`, `tests/run_prove_eval.py`.
- `every-order` skill: explores every order of events in a small Python model, reports the shortest order that breaks a rule, then replays every step and every forbidden event on the real code. `LEAN.md` covers proofs for calculations. `tests/test_orders.py`, `tests/run_orders_eval.py`.

### Fixed (V3.3, found by testing before release)

- `prove-it-saved`: kills are timed from the save just before them. With one measurement at the start, a computer that slowed down got every kill before the write began, and the attack passed without testing anything. Regression test `KillTiming`.
- `every-order`: a fix must keep existing calls working; a rule that cannot be kept that way is reported and asked about. Normal case after the change: 3 of 3.
- `every-order/LEAN.md`: the example is now checked with Lean 4.37.1.

### Added (V3.2, `docs/V3_2.md`)

- `did-it-stick` skill: measures whether a rule, memory or hook stopped its problem, from Claude Code transcripts before and after it was added (Fisher's exact test per session; no model call, read-only). Installed next to `3pkr-review` by `install.py`. `tests/test_stick.py`, and `tests/run_stick_eval.py` (5 live cases and a no-skill control).
- `tests/run_unit.py`: every unit test, one process per class, in parallel: 107 → 22 s for 68 → 85 tests.
- `tests/bench.py local --holdout`, with held-out retrieval queries written before measuring.

### Fixed (V3.2: skill memory; each reproduced first, each with a regression test)

- Parallel sessions could write the same id, and one fact was lost (21 of 80 in a stress test). Each change now runs under a per-skill file lock.
- A fact recorded after a torn log line was lost although `learn` answered "approve".
- `confirm`, `improve` without evidence and `reject` wrote secrets to the log. All commands check now.
- File paths and full git commit hashes were refused as secrets.
- Confirming a pending conflict left two contradicting facts both confirmed. The wrong one must be rejected first.
- `improve` could create an exact duplicate.
- On Windows, `recall`/`show` crashed on characters outside cp1252 (such as an arrow), and hook input with non-ASCII paths was misread.

### Changed (V3.2)

- Hooks skip calls that need no answer before loading any module, and Claude Code runs them with `python -S`: 248 → 86 ms per prompt and per code edit. Re-run `install.py` to get it.

### Added (pattern mode)

- Pattern-mode rules rewritten as a working loop: goal and success test first, one short question when the target is ambiguous, 2-3 cheap options before building anything that depends on the user's taste, plan-execute-verify with evidence, deterministic checks before model judgement, lean context, effort matched to stakes, saved lessons, and an honest report. ~400 tokens once per activation (estimated from length, was ~350 measured); still 0 per other prompt. 1 new test (68 unit tests in all).
- Optional pattern mode: `install.py ... --pattern on|off` adds a prompt hook (`kpr3_hooks.py pattern`; Claude Code and Codex `UserPromptSubmit`, Gemini CLI `BeforeAgent`; not OpenCode). A message that is exactly `give me the pattern` turns it on for the session (reply `How may i help you sir?` plus the mode's rules); `exit pattern` or the session's end turns it off; rules are re-added after compaction. Off switch `KPR3_HOOKS_OFF=pattern`. 7 new tests (67 unit tests in all). Live on Claude Code: activation, mid-mode, exit and a quoted false positive PASS; ~350 tokens once per activation, 0 added per other prompt, hook median 227 ms per prompt while installed. Codex and Gemini: MOCKED. See `docs/PLATFORMS.md#pattern-mode`.

### Added (V3: skills memory and knowledge governance, `docs/V3.md`)

- Skill memory: `.kpr3/kpr3_memory.py`, one append-only log per skill in `~/.kpr3/memory/`, shared by all platforms. Facts with evidence are confirmed, without evidence assumptions; duplicates and secrets are refused, contradictions become pending, improvements need evidence and keep history, `revert` rolls back. No model calls.
- `skill-load` hook: shows a skill's memory when it loads (Claude Code `Skill` / `UserPromptExpansion`, Gemini CLI `activate_skill`, OpenCode `skill`), once per skill per session; Codex lists skills with memory at session start instead.
- `install.py --scope user`: installs the core, hooks and skill once for every project (skill in `~/.agents/skills`, linked from `~/.claude/skills`); skips CLIs that are not installed; uninstall keeps memory and backups.
- `scripts/global_skills.py`: `plan`, `apply`, `describe`, `check`, `restore` for global skill folders, with backups and exact restore.
- `tests/bench.py` (startup tokens, skill-selection accuracy, memory retrieval, dedupe, hook latency), `tests/fixtures/skill_selection.json`, `tests/fixtures/select_project/`, `tests/fixtures/memory_bench.json`, `tests/test_memory.py`, `tests/test_global_skills.py`; new hook and user-scope installer tests (56 unit tests in all).

### Changed (V3)

- Hooks: an atomic per-session marker replaces the read-modify-write state file, so a user-scope and a project-scope copy never both speak; agent-doc detection covers user-level skills and instruction files.
- `tests/run_eval.py`: Claude runs with `--setting-sources project,local` (independent of user skills, plugins, hooks and CLAUDE.md; `--with-user-settings` restores the old condition); hooks get an empty memory store; a CLI error is UNVERIFIED instead of a false FAIL; a user-level copy that differs from the candidate is refused.
- `scripts/skill_audit.py` counts a linked skill folder once.
- Install: a modified skill folder is saved to `.kpr3/backups/` before it is replaced.
- Global skills on this machine (approved 2026-12-20, backed up): duplicate `reverse-engineer-anything` removed from `~/.claude/skills` (the `rea` plugin's newer copy remains), `ui-ux-pro-max` linked to its single source, seven design-skill descriptions rewritten to disjoint jobs.

### Changed (V3.1: memory deduplication)

- `kpr3_memory.py learn` refuses only an exact duplicate (same normalized terms and polarity). A merely similar fact (term overlap ≥ 0.6, exact or by character trigrams) is stored and reported as a possible duplicate, to be resolved with `improve` / `reject`; nothing is merged or dropped automatically. New `similar [skill]` command; `stats` counts pending entries and possible duplicates. Malformed but valid-JSON log lines are skipped instead of breaking reads.
- `tests/bench.py dedup [--holdout]` grades labelled pairs (`tests/fixtures/dup_pairs.json`, `dup_pairs_holdout.json`); `bench.py local` also reports flagged duplicates. 4 new memory tests and a CLI check for `stats` / `similar` (60 unit tests in all).

**V3.1 results** (`docs/V3.md` §4): duplicates caught 2/16 → 14/16 (holdout 2/10 → 9/10); distinct facts refused 1/14 → 0/14; distinct facts flagged 0/14 → 4/14 (holdout 0/8 → 6/8, all differing in a number or subject: Pending); retrieval top-1 10/12 → 9/12 strict (11/12 counting flagged restatements).

**V3 results** (`docs/V3.md` §4): fixture 21/21 on all 5 Claude runs (grader and answer key unchanged), missing 3/3, failure 4/4. Design-skill selection 27/48 → 38/48. Startup tokens unchanged (63,297 → 63,304). Memory retrieval 10/12 top-1, duplicates 2/4 (paraphrases missed). Hook median +25-35 ms. Codex V3 runs blocked (workspace out of credits).

### Added

- `docs/GUIDE.md`: getting the repo, trying it out, install scopes, adoption in new and existing projects, example prompts, day-to-day use, limits.
- Cross-platform support: `AGENTS.md` holds the shared rules (read by Codex and OpenCode; imported by `CLAUDE.md` and the new `GEMINI.md` via `@AGENTS.md`); `.agents/skills/3pkr-review/` is an identical copy of the skill for Codex and Gemini CLI.
- Hooks: `.kpr3/kpr3_hooks.py`, one standard-library core with Claude Code, Codex, Gemini CLI and OpenCode adapters. `session-start` adds one line when `docs/DECISIONS.md` has pending entries; `post-edit` reminds the agent, once per doc per session, to run `3pkr-review` after editing an agent doc. Never blocks, no network, 10 s timeout, `KPR3_HOOKS_OFF` switch. Registered in `.claude/settings.json`, `.codex/hooks.json`, `.gemini/settings.json`, `.opencode/plugins/kpr3.js`.
- `scripts/install.py`: install, `--check`, upgrade and `--uninstall` per platform; project files only, idempotent, keeps existing settings, atomic writes with `.kpr3.bak` backups, refuses invalid JSON, picks a working Python 3 per OS.
- Tests: `tests/grade.py` (automatic grader), `tests/run_eval.py` (headless graded runs on Claude Code, Codex and Gemini CLI, isolated from the answer key), `tests/test_grade.py` and `tests/test_hooks.py` (26 unit tests), `.github/workflows/tests.yml` (Windows, Linux, macOS; runs once pushed).
- `scripts/skill_audit.py`: per-session token cost of installed skills, duplicate names, overlapping descriptions.
- Docs: `docs/PLATFORMS.md` (compatibility matrix, logical-to-native event map, measured costs), `docs/V2_REVIEW.md` (review of the V2 briefs with all measured results), `docs/REGISTRY.md` (technology registry), `docs/V2_DIRECTIVE.md` (verbatim V2 brief).

### Changed

- `3pkr-review`: a rule whose named means (a package, tool, or service) is disproved is now Pending, keeping the requirement and listing maintained alternatives without adopting one (user decision, 2026-12-20). Pending markers are appended to the end of each rule's line. The description is in plain words and names its boundary with `writing-for-agents`.
- README restructured: the problem first, a one-command install, and a description of every skill, hook and script.
- `CLAUDE.md` now imports `AGENTS.md` and keeps only Claude Code lines.

**Results** (`docs/V2_REVIEW.md` §5, §7): before, 3 fixture runs scored 20/21 (answer-key item 7). After, 6 Claude fixture runs and 3 Claude runs without naming the skill scored 21/21; Codex scored 21/21 on both cases; missing-input 3/3 and failure 4/4 throughout. A first marker rewording scored 18/21 and was rejected. Gemini CLI could not run on this machine's account; OpenCode is not installed.

### Fixed

- Install commands in the guide now run from inside the project with one path variable; pasting `<placeholder>` paths literally caused "Illegal characters in path".
- Portability for other users: `CLAUDE.md` no longer depends on a personal `~/.claude/CLAUDE.md`; its evidence rules are now in the file itself. Test and install commands cover macOS/Linux as well as Windows, and every placeholder is defined.

## [0.1.0] — 2026-12-20

### Added

- `docs/MASTER_DIRECTIVE.md`: the source directive, kept verbatim as the baseline.
- `CLAUDE.md`: always-loaded project rules (memory format, skill standards, test-tool selection), condensed from the directive. Rules already in the user's global `~/.claude/CLAUDE.md` (evidence, verification, honest reporting) are not repeated.
- `3pkr-review` skill: the six-step review (read, classify, baseline, apply, validate, report) with five outcomes: Approve, Improve, Reject, Superseded, Pending.
- `tests/fixtures/sample-memory.md` with 11 planted issues, and the `tests/EXPECTED.md` answer key.
- `docs/DECISIONS.md`, `README.md`, this changelog, `.gitignore`.
- MIT `LICENSE` and a git repository, so the skill uses commits as baselines.

### Changed

- The 3PKR procedure, knowledge states, and report format moved from `CLAUDE.md` into the skill, so each rule is written in one place and loads only when needed.
- Skill, after two blind test runs on the fixture: added the rule / claim / structure item kinds and a test to tell rules from claims; splitting compound lines; a definition of an explicit approval; which duplicate survives; when absence counts as evidence; pending markers with a path that resolves from the target; sources cited by baseline line; source fields on every DECISIONS.md entry; "3KPR" as a trigger word.

**Test results**

- Run 1 (first skill draft): 10 of 11 outcomes matched the answer key; the mismatch was an answer-key error, since fixed.
- Run 2 (revised skill, records in a subfolder): every outcome matched, and the pending markers resolved. Its feedback produced the final clarifications above; that final wording has not been re-run.
