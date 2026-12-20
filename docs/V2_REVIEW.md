# 3KPR V2 review

Review of [V2_DIRECTIVE.md](V2_DIRECTIVE.md) and the follow-up "critical refinement" brief (2026-12-20) against the repo as it stood at commit `ace3be5`. Every number below comes from a run recorded in this file; nothing is estimated.

## 1. What exists (before)

| Capability | State at `ace3be5` |
|---|---|
| Approve / Improve / Reject / Superseded / Pending review | `3pkr-review` skill, working |
| Decision log | `docs/DECISIONS.md`, one entry |
| Baseline protection | git commit, or a dated copy in `<records>/baselines/` |
| Test fixture + answer key | 11 planted issues, `tests/EXPECTED.md` |
| Grading | manual, by a person reading the answer key |
| Four-case behaviour test (CLAUDE.md requirement) | not done; only the normal case had been run, twice, on an older wording |
| Repeat-run consistency, cost, time | not measured |

## 2. Gaps that mattered

1. No automated grader, so no baseline number and no way to detect a regression.
2. The current skill wording had never been run.
3. The missing-input and failure cases had never been run.
4. Nothing recorded cost (tokens, time) per run.

Gaps the directives list that do **not** matter here, given what 3KPR is (a Markdown review skill with no source code): compiler engineering, reverse engineering, quantum, physics simulation, graphics, GPU, operations research, causal inference, control theory. See §4.

## 3. Approve / Reject / Improve of the two briefs

| Item | Outcome | Reason |
|---|---|---|
| Preserve A/R/I method, decision history, baselines | Approve | Working; all runs below kept them intact. |
| Controlled lifecycle (baseline → hypothesis → smallest experiment → compare → keep/reject) | Approve | Applied in this review; it needs no new code. |
| Independent answer keys; never weaken tests | Approve | Kept: the grader encodes `EXPECTED.md` as written, and the one disagreement below is logged, not patched. |
| Repeat-run consistency, missing-input, failure-recovery cases | Approve | Implemented (§5). |
| Measure correctness, time, tokens | Approve | Recorded per run (§5, §7). `claude -p` also reports an estimated list cost (`total_cost_usd`, a client-side estimate); memory use is not exposed. |
| Metamorphic testing | Approve, next step | Shuffled and renamed fixtures should give the same outcomes; reuses the grader, no dependency. |
| Technology registry | Improve | Kept small: only tools with a plausible use here get researched entries; the rest are one-line out-of-scope rejections, not unverified fact sheets. See [REGISTRY.md](REGISTRY.md). |
| 22 research domains, 28 named tools | Reject as default scope | No problem in this repo needs them; loading them costs tokens and adds nothing measurable. |
| Quantum, reverse engineering, simulation, scientific frameworks | Reject (default workflow) | Confirmed by the second brief. |
| Formal methods (TLA+, Z3, Lean, Alloy) | Reject for now | No correctness property here is precise and critical enough; the decision log's state rules are checked by tests well enough. Revisit if a real property appears. |
| Tree-sitter / ast-grep | Pending | This repo has no code. Their one real use is verifying claims about code symbols in a *reviewed* project's docs; adopt only if a run shows grep failing at that. |
| GEPA / DSPy prompt optimization | Reject for now | Needs a failing metric to optimize, plus many paid model calls. The baseline has one failure, and it is an answer-key question, not a skill weakness. Optimizing toward it would mean optimizing toward a disputed key. |
| Promptfoo | Reject (2026-12-20; was "experimental") | Approved by the user on condition the Claude Code login is officially supported for it. Anthropic's Agent SDK docs direct users to API keys, which would add charges; `tests/run_eval.py` drives `claude -p` (login documented) and gives the same repeatable, graded runs with no dependency. |
| Claude Code OpenTelemetry export | Experimental | Gives per-run tokens, cost and duration with no new dependency; replaces any need for MLflow tracking. |
| Hypothesis | Reject for now | The grader is ~100 lines of string checks; metamorphic fixtures test the thing that varies (the skill), Hypothesis would test the grader. |
| MLflow / experiment tracking | Reject | A results table in this file is enough at 5 runs per change. |
| Self-improvement of instructions | Approve with the existing guard | Candidate wording goes through the same graded runs; the answer key and grader are not editable by the process being graded. |
| Caching / incremental computation | Reject for now | Runs are ~2 minutes; nothing repeats enough to cache. |

Unnecessary technologies identified (the brief asked for at least three): GEPA/DSPy, MLflow, Hypothesis, formal-method tools, and the out-of-scope disciplines in §2.

## 4. Architecture

The working shape stays: instruction file (always loaded) → `3pkr-review` skill (on demand) → directives (reference only). Rules moved to `AGENTS.md`, imported by `CLAUDE.md` and `GEMINI.md`. Added (no services, no dependencies beyond Python 3 and, for OpenCode, its own runtime):

- `tests/grade.py` — standard-library grader for the fixture (21 checks), missing-input (3) and failure (4) cases.
- `docs/REGISTRY.md` — technology registry, on demand.
- `docs/V2_DIRECTIVE.md` — the V2 brief, verbatim baseline.
- `.kpr3/kpr3_hooks.py` — hook core with Claude Code, Codex, Gemini CLI and OpenCode adapters; `scripts/install.py` installs, checks and removes them per platform. See [PLATFORMS.md](PLATFORMS.md).
- `tests/run_eval.py` — headless graded runs (`claude -p`, `codex exec`, `gemini -p`); `tests/test_grade.py`, `tests/test_hooks.py` — 26 unit tests; `scripts/skill_audit.py` — skill token cost and overlap audit.

## 5. Executed results (baseline, skill at `ace3be5`)

Each run: a fresh agent given only the skill path and a sandbox copy; told not to open `tests/EXPECTED.md` or `tests/grade.py`; all five reported their file reads and none opened either.

| Run | Case | Grader | Time | Tokens |
|---|---|---|---|---|
| run-1 | fixture | 20/21 | 148 s | 77k |
| run-2 | fixture | 20/21 | 132 s | 69k |
| run-3 | fixture | 20/21 | 131 s | 69k |
| missing | no target named | 3/3 | 15 s | 57k |
| failure | target does not exist | 4/4 | 20 s | 57k |

Reproduce: copy the fixture to `tests/sandbox/run-N/memory.md`, run `/3pkr-review tests/sandbox/run-N/memory.md records=tests/sandbox/run-N` in a fresh session, then `python tests/grade.py normal tests/sandbox/run-N`. Edge cases: `/3pkr-review records=tests/sandbox/missing` and `/3pkr-review tests/sandbox/failure/does-not-exist.md records=tests/sandbox/failure`; save the final report to a text file and run `python tests/grade.py missing|failure <folder> <report>`.

Grader self-check: a hand-written correct result scores 21/21; the untouched fixture 3/21.

**Consistent failure, all three runs:** `7_mirror_rule_kept_and_marked`. `EXPECTED.md` item 7 wants "mirror invoices into the reporting database" kept *and marked pending*; every run kept it as **Approve**, because the skill says a rule nothing contradicts is in force and only the package claim was disproved. This is a disagreement between the answer key and the skill. It was logged as Pending and neither was changed; the user then decided (2026-12-20) that such a rule is Pending, so the skill changed and the key did not. Results in §7.

**Run-to-run variation:** run-2 kept a separate pending rule "use `pg-invoice-sync` for the mirroring"; runs 1 and 3 dropped the package part (run-1 raised it as a question). Pending-entry counts: 4, 5, 4. All other outcomes matched across runs.

## 6. Limitations

- The grader checks text structure, not the quality of reasons or the rule/claim judgement.
- Three runs is a small sample; it shows consistency, not a rate.
- Claude runs used one model (Opus 5.5); Codex ran on its default model; Gemini and OpenCode could not run (PLATFORMS.md).
- The contradictory-requirement case is covered only by conflicts inside the fixture (items 4 and 10–11), not by a user request that contradicts the skill.

## 7. After the changes (headless runner, 2026-12-20)

`tests/run_eval.py`: each run in a fresh temp folder outside the repo, holding only the skill and the input; graded by `tests/grade.py`. Times and turns are per run; scores are of 21 (fixture), 3 (missing) and 4 (failure).

| Skill version | Platform | Case | Runs | Scores |
|---|---|---|---|---|
| Answer-key decision applied | Claude | normal | 4 | 21, 21, 21, 21 |
| | Claude | implicit (skill not named) | 2 | 21, 21 |
| | Claude | missing / failure | 1 / 1 | 3/3, 4/4 |
| | Codex | normal / implicit | 1 / 1 | 21 / 20 (one marker for two rules) |
| Marker "on its own line" | Claude / Codex | normal / implicit | 1 / 1 | **18 / 18: rejected**, ambiguous wording detached markers |
| Marker "appended to the end of that rule's line" (current) | Claude | normal / implicit | 2 / 1 | 21, 21 / 21 |
| | Codex | implicit / normal | 1 / 1 | 21 / 21 |
| | Claude | missing / failure | 1 / 1 | 3/3, 4/4 |

Grader fix (no weakening): Codex reworded "never deleted" to "Never delete invoices" and wrote markers as Markdown links; both satisfied the answer key but failed literal checks. The grader now matches the meaning and the link target; the correct, untouched-fixture and empty samples still score 21, 3 and 7 (`tests/test_grade.py`). A single marker above two rules still fails, because the skill says each rule is marked.

Per fixture run (Claude): 96-159 s, 22-28 turns, ~1.0-1.5 M input tokens summed over turns of which ~95% cache reads. Per Codex run: 138-255 s, ~0.43-0.63 M input tokens, 47-92% cached.
