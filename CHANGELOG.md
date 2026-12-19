# Changelog

All notable changes to this project are recorded here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- `docs/GUIDE.md`: getting the repo, trying it out, install scopes, adoption in new and existing projects, example prompts, day-to-day use, limits.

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
