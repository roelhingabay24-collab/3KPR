# Decisions

Open questions and retired decisions. Confirmed decisions live in the operational docs (`CLAUDE.md`, skills); this file holds everything else. One dated line per entry, with its source.

## Pending

- 2026-12-20 — Tree-sitter / ast-grep: adopt only if a run shows grep failing to verify code-symbol claims. (source: V2 review §3)

- 2026-12-21 — Paraphrased duplicates in skill memory: the deterministic similarity check catches restatements (2/4 in `tests/fixtures/memory_bench.json`) but not paraphrases ("Apply schema changes first, then bounce the API"). Adopt embeddings or a model-based check only if paraphrased duplicates pile up in real stores (`kpr3_memory.py stats` / `show --all`). Update 2026-12-21: trigram term matching now flags 14/16 duplicates (holdout 9/10); the misses are paraphrases with few shared words. (source: `docs/V3.md` §4)

- 2026-12-21 — Possible-duplicate false alarms in skill memory: the holdout flags 6/8 distinct facts, each differing from its pair in a number or its subject (2 MB / 200 MB, 72 h / 24 h, image / video); the dev set shows the same pattern (250 / 100, Tailwind 4 / 3). Candidate rule: different numbers mean different facts. Not applied: the holdout has been seen, so a rule chosen now needs new held-out pairs to measure it. A false alarm only adds a note; nothing is lost. (source: `docs/V3.md` §4, `tests/results/bench.jsonl` label v3.1)

- 2026-12-22 — Remind the agent at the end of a session to record what a skill taught it? Not adopted: since skill memory shipped, 6 real sessions loaded a skill and 3 recorded something, which is too little history to call it a problem. Measure again with `did-it-stick` after more use. (source: `docs/V3_2.md` §5)

- 2026-12-23 — Finish `drafts/fast-render`? About 6 times faster on one real film with quality held on a short section; parked at the user's request. (source: `drafts/fast-render/README.md`)

## Superseded

- 2026-12-20 — Pending: "Global skill set (outside this repo; needs your approval, nothing was changed)" → resolved by the user's approval of all three findings with backups (2026-12-20): the `reverse-engineer-anything` copy in `~/.claude/skills` moved out (Claude loads the plugin's newer v49), the design-skill descriptions rewritten to disjoint jobs, the last real mirror copy replaced by a link. Done with `scripts/global_skills.py`, backups in `~/.kpr3/backups/`. (approved 2026-12-20 by the user; source: commit 2f8a177 `docs/DECISIONS.md`:9)

- 2026-12-20 — Skill: "a rule nothing contradicts is in force, unless its stated reason is a disproved claim" → replaced by "…unless its stated reason, or the means it names (a package, tool, or service), is a disproved claim; then it is Pending" (approved 2026-12-20 by the user, answering the answer-key-vs-skill question; source: commit ace3be5 `.claude/skills/3pkr-review/SKILL.md`:16)
- 2026-12-20 — Formal methods "rejected for now: no measured weakness they would fix" → replaced for model checking and Lean by the `every-order` skill, asked for by the user on 2026-12-23. The other tools on that line stay rejected. (source: `docs/V3_3.md`)
- 2026-12-20 — Promptfoo as the next eval trial (V2_REVIEW §3, "Experimental") → replaced by rejection (see Rejected) (approved with conditions 2026-12-20 by the user; source: baselines/2026-12-20-V2_REVIEW.md:42)

## Rejected

- 2026-12-23 — Quantum computing in a skill — rejected: nothing in these skills runs on quantum hardware, and a simulator on a laptop is slower than ordinary code for the same job. Revisit if a user has a problem and hardware where it is measured to win. (source: `docs/V3_3.md` §4)

- 2026-12-22 — Fuzzy (trigram) matching in memory `recall` — rejected: held-out queries already score 13/14 with 0/4 false hits, so there is almost nothing to gain and noise to lose. The 9/12 on the older fixture mostly counts a flagged restatement as a miss. (source: `docs/V3_2.md` §2)
- 2026-12-22 — A skill that mines transcripts for repeated corrections, or turns rules into hooks — rejected as a new skill: several exist (`self-review`, `autoskill`, `rule2hook`). `did-it-stick` covers the step after them. (source: `docs/V3_2.md` §4)

- 2026-12-21 — "`~/.agents/skills` mirrors 31 of `~/.claude/skills`" — 29 of the 31 were already junctions into `~/.agents/skills` (made by the `skills` CLI); only `ui-ux-pro-max` and `reverse-engineer-anything` were real copies. The audit compared the same files through two paths; `skill_audit.py` now counts a linked folder once. (source: commit 2f8a177 `docs/DECISIONS.md`:9)
- 2026-12-21 — "OpenCode sees two identical copies of a skill in `.claude/skills` and `.agents/skills`" — OpenCode selects skills by ID and "the source registered later supplies the skill that OpenCode loads" (`.agents` after `.claude`): one copy is loaded. (source: commit 2f8a177 `docs/PLATFORMS.md`:38; opencode.ai/docs/skills)
- 2026-12-21 — A Codex skill-load hook on its shell tool (`PostToolUse` `Bash`, detecting a `SKILL.md` read) — rejected: it would start Python (~400 ms) on every shell command Codex runs. Codex's session-start hook lists the skills that have memory instead. (source: `docs/V3.md` §2)
- 2026-12-21 — Recording raw tool errors into skill memory automatically — rejected: unverified by definition and may contain secrets or private paths. The agent records a lesson once it is verified, through `kpr3_memory.py`, which refuses secrets. (source: V3 brief §2, "never store unverified conclusions as established facts")
- 2026-12-21 — A vector store, embeddings service or database for skill memory — rejected: no measured need; one append-only JSONL log per skill, ranked by term overlap, retrieves 10/12 top-1 on the benchmark with no dependency and no model call. (source: `docs/V3.md` §4)
- 2026-12-21 — Per-skill memory files inside each skill folder — rejected: a skill update (e.g. `npx skills update`) replaces the folder, and each platform's copy would hold its own memory. One store in `~/.kpr3/memory/` serves every platform. (source: `docs/V3.md` §2)
- 2026-12-21 — Copying the 3PKR rules into every skill — rejected by the V3 brief ("avoid duplicating the 3PKR instructions inside every skill"); user-scope hooks apply the review to any agent doc or skill edited in any project. (source: V3 brief §1)

- 2026-12-20 — Skill marker wording "each marked on its own line with `(pending decision — …)`" — measured regression: Claude 18/21 and Codex 18/21 against 21/21; read as "put the marker on a separate line". Replaced by "appended to the end of that rule's line" (21/21 on 3 Claude runs and 1 Codex run). (source: `docs/V2_REVIEW.md` §7)
- 2026-12-20 — "Memory use and dollar cost are not exposed by the session" — `claude -p --output-format json` reports `total_cost_usd`, a client-side list-price estimate (code.claude.com/docs/en/agent-sdk/cost-tracking). (source: baselines/2026-12-20-V2_REVIEW.md:34)
- 2026-12-20 — "It works with Claude Code, Codex, Gemini CLI and OpenCode" — only Claude Code and Codex were verified live; Gemini CLI was blocked by the account and OpenCode is not installed. Corrected in the README. (source: baselines/2026-12-20-README.md:3)

- 2026-12-20 — Promptfoo with the Claude Agent SDK on the Claude Code login — rejected: Anthropic's Agent SDK docs direct users to API-key authentication ("Unless previously approved, Anthropic does not allow third party developers to offer claude.ai login…"), and an API key would add charges. `tests/run_eval.py` drives `claude -p` instead, whose subscription login is documented, and grades with `tests/grade.py`: the same repeatable eval with no new dependency. (source: code.claude.com/docs/en/agent-sdk/overview, /headless; user approval with conditions, 2026-12-20)

- 2026-12-20 — Load the full directive in `CLAUDE.md` every session — rejected: about 2.3× the per-turn tokens for rules that `CLAUDE.md` and the `3pkr-review` skill already carry in working form. The full text stays in `docs/MASTER_DIRECTIVE.md`. (source: user deferred to recommendation, 2026-12-20)
- 2026-12-20 — Default use of GEPA/DSPy optimization, MLflow, Hypothesis, formal-method tools, and the quantum / reverse-engineering / simulation / scientific disciplines — rejected for now: no measured weakness they would fix; reasons per item in `docs/V2_REVIEW.md` §3. (source: `docs/V2_DIRECTIVE.md`, follow-up brief 2026-12-20)
- 2026-12-20 — Intent recognition engine, dynamic skill router, machine-readable capability registry, and per-domain routing lists (UI, security, video, animation, database) — rejected: Claude Code already routes skills natively from their descriptions; a second layer adds per-prompt tokens and unverified tool claims to a Markdown-review repo. Event-by-event mapping in `docs/PLATFORMS.md`. (source: orchestration brief, 2026-12-20)
