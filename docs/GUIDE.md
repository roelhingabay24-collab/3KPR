# 3KPR user guide

How to try 3KPR, then add it to a project you already have or one you are starting. Everything below uses Claude Code (CLI or the VS Code extension); Codex, Gemini CLI and OpenCode are covered in [`PLATFORMS.md`](PLATFORMS.md).

**What you install:** one folder, `.claude/skills/3pkr-review/`. The skill needs no other file from this repo. The rest of the repo is its documentation, tests, and the source directive.

**What it does:** when Claude edits an agent doc (`CLAUDE.md`, a `SKILL.md`, a memory file, a project doc), it reviews every item in it. Confirmed rules stay, false or duplicate content goes, and anything uncertain is parked in `docs/DECISIONS.md` as a question for you instead of being deleted or silently kept.

**Placeholders** used below. Replace the whole placeholder, angle brackets included, with your real folder path (e.g. `<3KPR>` → `D:\code\3KPR`); the brackets themselves are not valid in a path.

| Placeholder | Means |
|---|---|
| `<3KPR>` | the folder where you cloned this repository |
| `<project>` | the root folder of the project you are adding 3KPR to |

---

## 0. Get it

```bash
git clone https://github.com/roelhingabay24-collab/3KPR.git
```

Or skip the manual steps: open your project in Claude Code and ask it to do the install (section 5 has the exact sentence).

---

## 1. Try it first (10 minutes, in this repo)

1. Open the `<3KPR>` folder in Claude Code and start a **new** session. Type `/` and check that `3pkr-review` is listed; if it is not, restart the session.
2. Make a fresh test copy, from the repo root:

   ```powershell
   # Windows (PowerShell)
   New-Item -ItemType Directory -Force tests\sandbox | Out-Null
   Copy-Item tests\fixtures\sample-memory.md tests\sandbox\memory.md -Force
   ```

   ```bash
   # macOS / Linux
   mkdir -p tests/sandbox && cp tests/fixtures/sample-memory.md tests/sandbox/memory.md
   ```

3. Run: `/3pkr-review tests/sandbox/memory.md records=tests/sandbox`
4. Read Claude's report, then open `tests/sandbox/memory.md` and `tests/sandbox/DECISIONS.md`.
5. Grade it against [`tests/EXPECTED.md`](../tests/EXPECTED.md). A good run keeps the 30-day and late-fee rules, drops the duplicate and the "write good code" line, supersedes the 45-day rule, corrects the SQLite claim, and leaves the delete-versus-void conflict for you to decide.

The run counts only if Claude never opened `EXPECTED.md`; you can see every file it read in the transcript. Repeat step 2 to reset. `tests/sandbox/` is git-ignored.

---

## 2. Install it

Pick one scope. Keep a single copy of the skill per machine or per project, so there is one version to update.

| Scope | Where the folder goes | Who gets it |
|---|---|---|
| One project | `<project>/.claude/skills/3pkr-review/` | everyone who clones that project (commit it) |
| All your projects | `%USERPROFILE%\.claude\skills\3pkr-review\` (Windows) or `~/.claude/skills/3pkr-review/` (macOS/Linux) | only you, on this machine |

Open a terminal **inside your project folder**, edit the first line to point at your clone of this repo, then run the block.

**Windows (PowerShell)**

```powershell
$kpr = "D:\code\3KPR"   # <- change to where you cloned 3KPR

# One project (the folder you are in)
New-Item -ItemType Directory -Force ".claude\skills" | Out-Null
Copy-Item -Recurse "$kpr\.claude\skills\3pkr-review" ".claude\skills\"

# OR all your projects
New-Item -ItemType Directory -Force "$env:USERPROFILE\.claude\skills" | Out-Null
Copy-Item -Recurse "$kpr\.claude\skills\3pkr-review" "$env:USERPROFILE\.claude\skills\"
```

**macOS / Linux**

```bash
KPR=~/code/3KPR   # <- change to where you cloned 3KPR

# One project (the folder you are in)
mkdir -p .claude/skills && cp -r "$KPR/.claude/skills/3pkr-review" .claude/skills/

# OR all your projects
mkdir -p ~/.claude/skills && cp -r "$KPR/.claude/skills/3pkr-review" ~/.claude/skills/
```

Check it worked: `.claude/skills/3pkr-review/SKILL.md` exists in your project (or in your home folder for the all-projects install). "Illegal characters in path" means a `<placeholder>` was pasted as-is.

Then start a new Claude Code session in the project and check that `/3pkr-review` is listed.

**One-command alternative (any platform, plus optional hooks):** `python "$kpr/scripts/install.py" .` (PowerShell) or `python3 "$KPR/scripts/install.py" .` (macOS/Linux) installs the skill and two hooks for Claude Code. Add `--platform codex,gemini,opencode` or `--platform all` for the other tools, `--check` to verify, `--uninstall` to remove. Details and each platform's support level: [`PLATFORMS.md`](PLATFORMS.md).

To make the review automatic for everyone on the project, paste this into the project's `CLAUDE.md` (create the file if it does not exist):

```markdown
## Agent docs

Run the `3pkr-review` skill on every change to CLAUDE.md, skills, memory files, or project docs. Open questions and retired decisions go in `docs/DECISIONS.md`.
```

---

## 3. A new project (starting from scratch)

1. `git init`, then install the skill for the project (section 2) and paste the `CLAUDE.md` snippet.
2. Write your first rules into `CLAUDE.md` as you decide them. Date and name the approver for rules that matter, for example "Invoices are due in 30 days (approved by finance, 2026-03-02)": that is what lets a later review tell which of two conflicting rules wins.
3. Commit. From now on, when Claude edits `CLAUDE.md` or adds a skill, it reviews the change, and open questions collect in `docs/DECISIONS.md`.
4. Answer the questions in `DECISIONS.md` when convenient. Tell Claude the answer ("bank transfer is our only accepted payment method"), and the next review turns it into a rule.

---

## 4. An existing project (docs already written)

Existing docs are where 3KPR pays off most: duplicates, stale rules, and unchecked claims build up there over time.

1. **Commit everything first.** The commit is the before-picture; if you dislike a result, `git checkout -- <file>` restores it.
2. Install the skill (section 2). If the project already has a `CLAUDE.md`, **add** the snippet to it; leave the rest of the file alone.
3. If the project already has a `docs/DECISIONS.md` for something else, pick another records folder and add it to every run, e.g. `records=docs/3kpr`.
4. Review one file at a time, starting with the most-loaded one:

   ```text
   /3pkr-review CLAUDE.md
   ```

5. Check the result with `git diff`. Look for: rules you rely on that disappeared (they should not), and items moved to `DECISIONS.md` that you can answer right away.
6. Commit, then continue with the next file: other `CLAUDE.md` files in subfolders, files in `.claude/skills/`, then project docs.
7. Claude Code's own auto-memory for the project lives outside the repo, in your home folder, and Claude knows where. Say "Run 3PKR on your memory for this project." It is not in git, so the skill saves a copy in `docs/baselines/` before editing.

---

## 5. What to say to Claude

Plain sentences work. The invoice rules below are examples; use your own. Name the file or the goal; the words "3PKR" or "3KPR" (or `/3pkr-review`) start the review.

| Goal | Say |
|---|---|
| Install it (from GitHub) | "Clone https://github.com/roelhingabay24-collab/3KPR into a temporary folder, install its 3pkr-review skill into this project, and add the CLAUDE.md snippet from its docs/GUIDE.md." |
| Install it (from a local clone) | "Install the 3pkr-review skill from `<3KPR>` into this project, and add the CLAUDE.md snippet from its docs/GUIDE.md." |
| Clean up one file | "Commit everything, then run 3PKR on CLAUDE.md." |
| Clean up a whole project | "Review all the agent docs in this project with 3PKR, one file at a time. Stop after each file so I can check the diff." |
| Clean up Claude's memory | "Run 3PKR on your memory for this project." |
| Add a rule | "Add a rule to CLAUDE.md: invoices are due in 30 days, approved by finance today." (the review runs on its own) |
| Build a skill | "Create a skill that writes release notes from git commits." (the review runs on its own) |
| See open questions | "Show me the pending decisions." |
| Answer one | "For the invoice-delete question: invoices are never deleted, only voided. Update the docs." |

---

## 6. Day-to-day use

| You want to | Do this |
|---|---|
| Review a file now | `/3pkr-review path/to/file.md` |
| Review what Claude just changed | `/3pkr-review` with no path |
| Keep decisions somewhere else | add `records=<folder>` |
| Answer a pending question | tell Claude the answer; the next review applies it and clears the entry |
| Undo a review | `git checkout -- <file>`, or copy back from `docs/baselines/` |
| Update the skill | copy the folder again from the latest 3KPR; see [`CHANGELOG.md`](../CHANGELOG.md) for what changed |
| Remove it | delete the `3pkr-review`, `did-it-stick`, `prove-it-saved` and `every-order` folders and the `CLAUDE.md` snippet |
| Use it in every project | `python scripts/install.py --scope user --platform all` (from the 3KPR folder) |
| See what a skill has learned | `python "$HOME/.kpr3/kpr3_memory.py" show <skill>` (PowerShell and bash); add `--all` for history and refused entries |
| Correct a learned fact | `kpr3_memory.py improve <skill> <id> "<better fact>" --evidence "..."`, or `reject <skill> <id> --reason "..."`; `revert <skill> <seq>` undoes either |
| Check whether a rule worked | "Did the rule about X stick?" or `/did-it-stick` (Claude Code transcripts only) |
| Check that saved data is really saved | "Prove that saves are safe in this app" or `/prove-it-saved` (on a test copy) |
| Find bugs that depend on the order of events | "Check this workflow in every order" or `/every-order` |
| Settle two facts that contradict | `kpr3_memory.py reject <skill> <id of the wrong one> --reason "..."`, then `confirm` the other |
| Turn pattern mode on for this session | type exactly `give me the pattern` (needs `install.py ... --pattern on` once); `exit pattern` turns it off |
| Disable pattern mode | `install.py <project or --scope user> --platform all --pattern off`; or set `KPR3_HOOKS_OFF=pattern` before starting the CLI |
| Tidy your global skills | `python scripts/global_skills.py plan`, then `apply`; `check` after skill updates |

Claude also runs the review on its own when it edits agent docs; typing the command is only needed when you want a review on demand.

## Limits to know

- `did-it-stick` sees only the Claude Code history still on your machine, and shows whether a problem dropped after a rule, not that the rule caused it.
- `prove-it-saved` samples: "0 lost" comes with the highest loss rate the sample still allows. Killing a process is not a power cut, and killing `curl` does not crash a server.
- `every-order` covers every order up to the size you model (for example two people and one order), not larger sizes or two events inside the same instant.
- `3pkr-review` reviews Markdown agent docs. Code is out of scope; use your normal tests and code review for that.
- A rule counts as in force when nothing contradicts it. The review keeps undocumented rules, and checks only the claims it can verify (files, installed tools, package registries, official docs).
- Between two conflicting approvals, the later date wins regardless of who approved. If authority matters, settle it in `DECISIONS.md`.
- Skill memory matches facts by shared words, not meaning: a paraphrase with few shared words is not caught as a duplicate, two facts that differ only in a number can be flagged as possible duplicates (the fact is still stored; `similar` lists them for you to resolve), and a query with different words can miss a fact. `recall <skill>` with no query lists everything.
