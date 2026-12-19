# 3KPR — Three-Part Knowledge Refinement for Claude Code

3KPR keeps AI Skills, `CLAUDE.md` files, memory, and project docs accurate and lean. Every change to an agent document goes through one review: each item in the file is **approved** (kept), **improved** (reworded, same meaning), **rejected** (removed), **superseded** (replaced by a later decision), or left **pending** (parked for a human decision). Nothing uncertain is silently deleted, and nothing confirmed is silently changed.

## How it is built

Three layers, from always-loaded to on-demand, so the per-turn token cost stays small:

| Layer | File | Loaded |
|---|---|---|
| Project rules | [`CLAUDE.md`](CLAUDE.md) | every Claude Code session in this folder |
| Review procedure | [`.claude/skills/3pkr-review/SKILL.md`](.claude/skills/3pkr-review/SKILL.md) | when Claude edits an agent doc, or when you type `/3pkr-review` |
| Full source directive | [`docs/MASTER_DIRECTIVE.md`](docs/MASTER_DIRECTIVE.md) | only when something points to it |

`docs/MASTER_DIRECTIVE.md` is the original directive, kept word for word as the baseline. `CLAUDE.md` and the skill are its working form; if they ever disagree with it, the directive wins until the change is approved and logged.

## Repository structure

```text
3KPR/
├── CLAUDE.md                     Project rules for Claude Code (always loaded)
├── README.md                     This guide
├── CHANGELOG.md                  Every shipped change, newest first
├── LICENSE                       MIT
├── .gitignore
├── .claude/
│   └── skills/
│       └── 3pkr-review/
│           └── SKILL.md          The review procedure (/3pkr-review)
├── docs/
│   ├── GUIDE.md                  How to test, install, and use it in new or existing projects
│   ├── MASTER_DIRECTIVE.md       Source directive, verbatim baseline
│   ├── DECISIONS.md              Pending / superseded / rejected decisions
│   └── baselines/                Pre-edit copies, only for targets with uncommitted changes
└── tests/
    ├── fixtures/
    │   └── sample-memory.md      Test input with 11 planted issues
    ├── EXPECTED.md               Answer key for grading a test run
    └── sandbox/                  Scratch copy for test runs (git-ignored)
```

## Install

Get it: `git clone https://github.com/roelhingabay24-collab/3KPR.git`

Step-by-step instructions for new and existing projects: [`docs/GUIDE.md`](docs/GUIDE.md). In short:

**This repo:** open the folder in Claude Code (CLI or VS Code). `CLAUDE.md` loads automatically and `/3pkr-review` appears in the skill list. If it does not, restart the session.

**Another project:** copy `.claude/skills/3pkr-review/` into that project's `.claude/skills/`, and copy the sections of `CLAUDE.md` you want into its `CLAUDE.md`.

**Every project on your machine:** copy `.claude/skills/3pkr-review/` into the `.claude/skills/` folder in your home directory (`%USERPROFILE%\.claude\skills\` on Windows, `~/.claude/skills/` on macOS/Linux).

## Use

- **Automatic:** when Claude creates or edits a `SKILL.md`, `CLAUDE.md`, memory file, or project doc, the skill's description tells it to run the review.
- **By hand:** `/3pkr-review path/to/file.md`
- **Different records folder:** `/3pkr-review path/to/file.md records=some/folder` puts `DECISIONS.md` and `baselines/` there instead of `docs/`.

A run reads the file and sorts each item into a **rule** (something the project decides, which stands unless contradicted) or a **claim** (something about the outside world, which needs evidence). It then classifies every item with a reason, saves a baseline, rewrites the file, logs decisions, checks the result against the baseline, and reports. Pending items are the questions that need you; answer them and the next run moves them to their final place.

## Test it

1. Make a fresh sandbox copy, from the repo root:

   ```powershell
   # Windows (PowerShell)
   New-Item -ItemType Directory -Force tests\sandbox | Out-Null
   Copy-Item tests\fixtures\sample-memory.md tests\sandbox\memory.md -Force
   ```

   ```bash
   # macOS / Linux
   mkdir -p tests/sandbox && cp tests/fixtures/sample-memory.md tests/sandbox/memory.md
   ```

2. In Claude Code: `/3pkr-review tests/sandbox/memory.md records=tests/sandbox`
3. Compare the report, `tests/sandbox/memory.md`, and `tests/sandbox/DECISIONS.md` with [`tests/EXPECTED.md`](tests/EXPECTED.md). If the transcript shows Claude opened `EXPECTED.md`, the run does not count; start a new session and repeat.

Repeat step 1 to reset.

## Working agreement

1. Change agent docs through the review; it owns the outcomes and the decision log.
2. Open questions live in [`docs/DECISIONS.md`](docs/DECISIONS.md) until someone answers them.
3. Every shipped change gets a [`CHANGELOG.md`](CHANGELOG.md) entry under a [Semantic Versioning](https://semver.org) number: patch for wording fixes, minor for new rules or skills, major for changes that alter existing behaviour.
4. Only report a test as passed after it was run and its result observed.
5. Commit the target before running a review on it; the commit then serves as the baseline and no copy is needed.

## License

[MIT](LICENSE)
