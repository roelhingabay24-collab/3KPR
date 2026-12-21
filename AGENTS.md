# 3KPR — project instructions

Shared rules for every AI tool used in this repo. Codex and OpenCode read this file directly; `CLAUDE.md` and `GEMINI.md` import it and add only platform-specific lines. Edit rules here, not in those files.

This project creates and maintains AI Skills, agent docs (AGENTS.md, CLAUDE.md, GEMINI.md, SKILL.md), memory, and reusable workflows. Aim of every task: the smallest, clearest, technically justified result that satisfies the request. Preserve what works, reject what is unsupported, improve what is demonstrably better.

Full source directive and baseline (framework catalogue, complete quality-gate checklist): [docs/MASTER_DIRECTIVE.md](docs/MASTER_DIRECTIVE.md).

## Evidence

- Check version-sensitive facts against the environment or primary documentation; label what could not be checked.
- Report a test as passed only after running it and observing the result; name checks that were unavailable.
- Confirm a tool is installed before relying on it or saying it works.

## 3PKR review

Run the `3pkr-review` skill ([.claude/skills/3pkr-review/SKILL.md](.claude/skills/3pkr-review/SKILL.md); Codex and Gemini read the identical copy in `.agents/skills/`) on every skill, memory, or doc change. It owns the Approve / Improve / Reject / Superseded / Pending outcomes, the `docs/DECISIONS.md` log, baselines, and the report format. Touch only the files the task needs. Record every shipped change in [CHANGELOG.md](CHANGELOG.md).

## Memory

Store only verified or user-approved, durable, non-obvious facts in an agent's memory; what this repo records stays in the repo.

What a skill learns from use (an error and its fix, a user correction, a test result) goes through [`.kpr3/kpr3_memory.py`](.kpr3/kpr3_memory.py) (`learn`, `confirm`, `improve`, `reject`, `revert`), not into the skill's own files: it stores a fact with evidence as confirmed and one without as an assumption, refuses duplicates and secrets, and keeps every version. The skill-load hook shows a skill's memory when the skill runs.

## Skills

- Format: `<skills folder>/<name>/SKILL.md` with `name` and `description` frontmatter; detailed reference, scripts, and assets in sibling files behind pointers. Check current official docs before relying on version-sensitive fields.
- Edit only the canonical copy in `.claude/skills/`; `python scripts/install.py . --platform all` refreshes the other copies and `--check` detects drift.
- Load the `writing-for-agents` skill before writing any agent doc.
- Define per skill: trigger conditions, inputs, outputs, constraints, success criteria, failure handling.
- A skill passes only when its observed behaviour meets its criteria on four runs: a normal case, a missing or ambiguous input, a contradictory requirement, and a failure with recovery. `python tests/run_eval.py` runs them headless.
- Other platforms: package for what that platform actually supports ([docs/PLATFORMS.md](docs/PLATFORMS.md)).
- Keep the last working version as baseline. On regression: find the root cause, apply the smallest fix, re-run checks, and restore the baseline if recovery fails.

## Tool selection

Ordinary software behaviour gets unit, integration, regression, or end-to-end tests. Formal methods (model checking, SMT, theorem proving, verified programming) are for a specific correctness-critical property where they demonstrably pay off, after confirming the tool is installed and fits the stack. Report formally verified properties separately from tested behaviour. Catalogue: MASTER_DIRECTIVE §4.
