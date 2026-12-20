# Decisions

Open questions and retired decisions. Confirmed decisions live in the operational docs (`CLAUDE.md`, skills); this file holds everything else. One dated line per entry, with its source.

## Pending

- 2026-12-20 — Tree-sitter / ast-grep: adopt only if a run shows grep failing to verify code-symbol claims. (source: V2 review §3)

- 2026-12-20 — Global skill set (outside this repo; needs your approval, nothing was changed): (1) `reverse-engineer-anything` loads twice in Claude Code, as `~/.claude/skills/reverse-engineer-anything` and as the `rea` plugin's skill: keep one. (2) Ten design/UI skills compete for the same requests (`refero-design` calls itself the default over the others); mark the ones you use least `disable-model-invocation: true` (reversible) to stop the competition and cut ~400-900 description tokens per session. (3) `~/.agents/skills` mirrors 31 of `~/.claude/skills`: no duplicate for Claude Code, Codex or Gemini, but OpenCode reads both folders. Evidence: `python scripts/skill_audit.py`. (source: skill audit, 2026-12-20)

## Superseded

- 2026-12-20 — Skill: "a rule nothing contradicts is in force, unless its stated reason is a disproved claim" → replaced by "…unless its stated reason, or the means it names (a package, tool, or service), is a disproved claim; then it is Pending" (approved 2026-12-20 by the user, answering the answer-key-vs-skill question; source: commit ace3be5 `.claude/skills/3pkr-review/SKILL.md`:16)
- 2026-12-20 — Promptfoo as the next eval trial (V2_REVIEW §3, "Experimental") → replaced by rejection (see Rejected) (approved with conditions 2026-12-20 by the user; source: baselines/2026-12-20-V2_REVIEW.md:42)

## Rejected

- 2026-12-20 — Skill marker wording "each marked on its own line with `(pending decision — …)`" — measured regression: Claude 18/21 and Codex 18/21 against 21/21; read as "put the marker on a separate line". Replaced by "appended to the end of that rule's line" (21/21 on 3 Claude runs and 1 Codex run). (source: `docs/V2_REVIEW.md` §7)
- 2026-12-20 — "Memory use and dollar cost are not exposed by the session" — `claude -p --output-format json` reports `total_cost_usd`, a client-side list-price estimate (code.claude.com/docs/en/agent-sdk/cost-tracking). (source: baselines/2026-12-20-V2_REVIEW.md:34)
- 2026-12-20 — "It works with Claude Code, Codex, Gemini CLI and OpenCode" — only Claude Code and Codex were verified live; Gemini CLI was blocked by the account and OpenCode is not installed. Corrected in the README. (source: baselines/2026-12-20-README.md:3)

- 2026-12-20 — Promptfoo with the Claude Agent SDK on the Claude Code login — rejected: Anthropic's Agent SDK docs direct users to API-key authentication ("Unless previously approved, Anthropic does not allow third party developers to offer claude.ai login…"), and an API key would add charges. `tests/run_eval.py` drives `claude -p` instead, whose subscription login is documented, and grades with `tests/grade.py`: the same repeatable eval with no new dependency. (source: code.claude.com/docs/en/agent-sdk/overview, /headless; user approval with conditions, 2026-12-20)

- 2026-12-20 — Load the full directive in `CLAUDE.md` every session — rejected: about 2.3× the per-turn tokens for rules that `CLAUDE.md` and the `3pkr-review` skill already carry in working form. The full text stays in `docs/MASTER_DIRECTIVE.md`. (source: user deferred to recommendation, 2026-12-20)
- 2026-12-20 — Default use of GEPA/DSPy optimization, MLflow, Hypothesis, formal-method tools, and the quantum / reverse-engineering / simulation / scientific disciplines — rejected for now: no measured weakness they would fix; reasons per item in `docs/V2_REVIEW.md` §3. (source: `docs/V2_DIRECTIVE.md`, follow-up brief 2026-12-20)
- 2026-12-20 — Intent recognition engine, dynamic skill router, machine-readable capability registry, and per-domain routing lists (UI, security, video, animation, database) — rejected: Claude Code already routes skills natively from their descriptions; a second layer adds per-prompt tokens and unverified tool claims to a Markdown-review repo. Event-by-event mapping in `docs/PLATFORMS.md`. (source: orchestration brief, 2026-12-20)
