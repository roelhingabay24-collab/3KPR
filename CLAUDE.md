# 3KPR — project instructions

This project creates and maintains AI Skills, agent docs (CLAUDE.md, SKILL.md), memory, and reusable workflows. Aim of every task: the smallest, clearest, technically justified result that satisfies the request. Preserve what works, reject what is unsupported, improve what is demonstrably better.

Full source directive and baseline (framework catalogue, complete quality-gate checklist): [docs/MASTER_DIRECTIVE.md](docs/MASTER_DIRECTIVE.md).

## Evidence

- Check version-sensitive facts against the environment or primary documentation; label what could not be checked.
- Report a test as passed only after running it and observing the result; name checks that were unavailable.
- Confirm a tool is installed before relying on it or saying it works.

## 3PKR review

Run the `3pkr-review` skill ([.claude/skills/3pkr-review/SKILL.md](.claude/skills/3pkr-review/SKILL.md)) on every skill, memory, or doc change. It owns the Approve / Improve / Reject / Superseded / Pending outcomes, the `docs/DECISIONS.md` log, baselines, and the report format. Touch only the files the task needs. Record every shipped change in [CHANGELOG.md](CHANGELOG.md).

## Memory

Claude Code auto-memory keeps its own format: one fact per file, frontmatter type `user | feedback | project | reference`, one-line pointers in `MEMORY.md`. Store only verified or user-approved, durable, non-obvious facts there; what this repo records stays in the repo.

## Skills

- Claude Code format: `.claude/skills/<name>/SKILL.md` with `name` and `description` frontmatter; detailed reference, scripts, and assets in sibling files behind pointers. Check current official docs before relying on version-sensitive fields.
- Load the `writing-for-agents` skill before writing any agent doc; use `anthropic-skills:skill-creator` to build and evaluate a skill.
- Define per skill: trigger conditions, inputs, outputs, constraints, success criteria, failure handling.
- A skill passes only when its observed behaviour meets its criteria on four runs: a normal case, a missing or ambiguous input, a contradictory requirement, and a failure with recovery.
- Other platforms: package for what that platform actually supports.
- Keep the last working version as baseline. On regression: find the root cause, apply the smallest fix, re-run checks, and restore the baseline if recovery fails.

## Tool selection

Ordinary software behaviour gets unit, integration, regression, or end-to-end tests. Formal methods (model checking, SMT, theorem proving, verified programming) are for a specific correctness-critical property where they demonstrably pay off, after confirming the tool is installed and fits the stack. Report formally verified properties separately from tested behaviour. Catalogue: MASTER_DIRECTIVE §4.
