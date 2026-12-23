# 3KPR — keep your agent's instructions true

Your AI coding agent follows its instruction files (`CLAUDE.md`, `AGENTS.md`, `GEMINI.md`, skills, memory) to the letter, including the parts that are duplicated, out of date, or simply wrong. 3KPR is four small skills, plus the hooks and tests around them. Two look after your instructions: one keeps those files accurate and lean, the other measures whether a rule in them actually worked. Two attack your app: one checks that saved data is really saved, the other looks for bugs that depend on the order of events. It is built for **Claude Code**, **Codex**, **Gemini CLI** and **OpenCode**. It has been verified live on Claude Code and Codex; Gemini CLI and OpenCode support is tested with simulated hook payloads only. Details per platform: [`docs/PLATFORMS.md`](docs/PLATFORMS.md).

## Why

**#1: Instructions rot.** Rules get copied twice, contradict each other, or cite a package that never existed, and the agent obeys all of it.
**Fix:** `3pkr-review` goes through a file item by item. It **approves** confirmed rules, **improves** wording without changing meaning, **rejects** false or duplicate content, marks rules replaced by a later approval as **superseded**, and leaves anything it cannot settle **pending** for you.

**#2: Uncertain things get deleted, or treated as fact.** Neither is safe.
**Fix:** open questions go to `docs/DECISIONS.md` with their source. A rule that is still in question stays in the file, marked `(pending decision — see DECISIONS.md)`, so behaviour never changes silently.

**#3: Nobody notices when a doc changes.**
**Fix:** optional hooks remind the agent to run the review whenever it edits an agent doc, and say at session start how many decisions are waiting.

**#4: Skills ship untested.**
**Fix:** a fixture with 11 planted problems, an automatic grader, and a headless runner. Every change to the skill is re-run and compared before it ships.

**#5: Skills forget what they learned.** A skill hits the same error, or repeats a mistake you already corrected, in every new session.
**Fix:** skill memory. When a run proves something reusable, the agent records it with `kpr3_memory.py`: with evidence it is **confirmed**, without it stays an **assumption**, an exact duplicate is **rejected**, a likely restatement is stored and flagged for you to resolve, a contradiction becomes **pending**, and a better version **improves** the old one while keeping its history. The next time that skill loads, on any platform, its memory comes with it. No memory is loaded at session start.

**#6: Your global skills fight each other.** Copies drift apart, the same skill loads twice, and one skill's description claims to be the default for everything.
**Fix:** `scripts/global_skills.py` keeps one real copy per skill (linked, the way the `skills` CLI does), drops copies a plugin already provides, rewrites conflicting descriptions, and flags any that come back after an update. Every change is backed up and can be restored exactly.

**#7: You wrote the rule, and the agent still does it.** So you write it again, longer. Nobody checks whether the first one worked.
**Fix:** `did-it-stick` compares your real sessions before and after the rule was added: **held**, **not holding**, **recurring**, or **too early** to tell. When a rule fails, it looks for the cause (not loaded where the problem happens, unclear, or needs a check instead of more text). Claude Code transcripts only.

**#8: The app says "saved", and it was not.** Two people save at once, or one odd character arrives, and data disappears while every test passes.
**Fix:** `prove-it-saved` attacks a test copy with simultaneous saves, crashes mid-save and difficult text, then compares what the app *said* it saved with what a read finds.

**#9: It breaks only when things happen in an unlucky order.** Approve, change, reject, pay: tests try the orders someone thought of.
**Fix:** `every-order` explores every order in a small model (the method behind TLA+'s TLC checker), then replays each step on your real code. Checking the model alone would miss code that does not follow it.

## Install (one command)

```bash
git clone https://github.com/roelhingabay24-collab/3KPR.git
python 3KPR/scripts/install.py <your-project>                  # Claude Code
python 3KPR/scripts/install.py <your-project> --platform all   # or codex, gemini, opencode, comma-separated
python 3KPR/scripts/install.py <your-project> --check          # verify
python 3KPR/scripts/install.py --scope user --platform all     # or: every project at once
```

By default the installer writes project files only. `--scope user` installs once for all your projects instead (hooks in your user settings, the skill in `~/.agents/skills` with a link from `~/.claude/skills`); it merges with your existing settings and skips tools you have not installed. Both are safe to re-run, back up what they change, and `--uninstall` removes only what was added. You need Python 3 (`python3` on macOS/Linux). Step-by-step instructions, existing-project adoption, and example prompts: [`docs/GUIDE.md`](docs/GUIDE.md).

## Reference

### Skill

- **[3pkr-review](.claude/skills/3pkr-review/SKILL.md)**: reviews one agent doc (`CLAUDE.md`, `AGENTS.md`, `GEMINI.md`, `SKILL.md`, a memory file, a project doc) item by item. It keeps confirmed rules, removes false or duplicate content, and logs open questions in `DECISIONS.md`. The post-edit hook and the skill's description prompt the agent to run it after editing such a file. You can also type `/3pkr-review <file>` (Claude Code), mention `$3pkr-review` (Codex), or just ask to "clean up" a doc. It works alongside `writing-for-agents`, which covers how to write the doc in the first place.

- **[did-it-stick](.claude/skills/did-it-stick/SKILL.md)**: measures whether a rule, memory or hook stopped the problem it was written for. Ask "did the rule about X stick?" or type `/did-it-stick`. Its script reads your local Claude Code transcripts, read-only, with no network and no model call. Results and limits: [`docs/V3_2.md`](docs/V3_2.md).

- **[prove-it-saved](.claude/skills/prove-it-saved/SKILL.md)**: ask "is saved data really saved?" or type `/prove-it-saved`. For test copies only: it writes junk and kills saves.
- **[every-order](.claude/skills/every-order/SKILL.md)**: ask "can this workflow go wrong in some order?" or type `/every-order`. Needs only Python. It is not TLC and reads no TLA+. [LEAN.md](.claude/skills/every-order/LEAN.md) covers calculations that need a proof for every input. Evidence and limits for both: [`docs/V3_3.md`](docs/V3_3.md).

### Hooks (optional, installed by `install.py`)

- **session-start**: when `docs/DECISIONS.md` has open questions, the agent gets one line saying how many. It adds nothing when there are none.
- **post-edit**: after the agent edits an agent doc, it gets a reminder to run the review, at most once per doc per session. Code edits are ignored. With a user-scope install this covers skills and instruction files in every project.
- **skill-load**: when a skill runs, the agent gets that skill's memory (confirmed facts first, assumptions marked) and one line on how to record a new lesson; at most once per skill per session. Codex has no skill-load event, so its session start lists the skills that have memory.
- **pattern** (off unless installed with `--pattern on`): when your whole message is `give me the pattern`, the agent answers `How may i help you sir?` and, until you say `exit pattern` or the session ends, works in pattern mode: it is told to verify claims, find root causes, and carry the task through to validated results without needless questions. It changes no permission or safety rule. Live-tested on Claude Code; Codex and Gemini CLI wired but tested only with mocked payloads; not OpenCode. See [`docs/PLATFORMS.md`](docs/PLATFORMS.md#pattern-mode).

### Scripts

- **[scripts/install.py](scripts/install.py)**: install, check, upgrade, or remove 3KPR per platform, for one project or for all of them (`--scope user`).
- **[.kpr3/kpr3_memory.py](.kpr3/kpr3_memory.py)**: skill memory. `learn`, `confirm`, `improve`, `reject`, `revert`, `recall`, `show`, `stats`. One append-only log per skill in `~/.kpr3/memory/`, shared by every platform. No model calls.
- **[scripts/global_skills.py](scripts/global_skills.py)**: `plan`, `apply`, `describe`, `check` and `restore` for your global skill folders: one source of truth, no duplicates, no conflicting descriptions.
- **[scripts/skill_audit.py](scripts/skill_audit.py)**: lists every installed skill with its per-session token cost, and flags duplicate names and overlapping descriptions. Read-only.
- **[tests/run_eval.py](tests/run_eval.py)**: runs the review headless on the fixture in a scratch folder and grades it. It uses your CLI's own login and adds no API key.
- **[tests/grade.py](tests/grade.py)**: grades a run against the checkable items of [`tests/EXPECTED.md`](tests/EXPECTED.md).
- **[tests/bench.py](tests/bench.py)**: benchmarks: startup tokens, skill-selection accuracy on a set of design requests, and (no model calls) memory retrieval, deduplication and hook latency.

## Test it

```bash
python tests/run_unit.py                                  # unit tests in parallel, no model calls
python tests/run_eval.py --case all                       # live: normal, implicit (skill not named), missing input, failure
python tests/run_eval.py --platform codex --case normal   # same on Codex
python tests/run_stick_eval.py                            # live: did-it-stick, 5 cases; --without-skill for the control
python tests/run_prove_eval.py                            # live: prove-it-saved, 4 cases; same control option
python tests/run_orders_eval.py                           # live: every-order, 5 cases; same control option
```

To run by hand instead: copy `tests/fixtures/sample-memory.md` to `tests/sandbox/memory.md`, run `/3pkr-review tests/sandbox/memory.md records=tests/sandbox`, then `python tests/grade.py normal tests/sandbox`. A run counts only if the agent never opened `tests/EXPECTED.md` or `tests/grade.py`.

## Repository

```text
AGENTS.md            Shared rules (Codex and OpenCode read it; CLAUDE.md and GEMINI.md import it)
CLAUDE.md, GEMINI.md Platform entry points: @AGENTS.md plus 2-3 platform lines
.claude/skills/      3pkr-review, did-it-stick, prove-it-saved, every-order (canonical)   .agents/skills/  identical copies for Codex and Gemini
.kpr3/               kpr3_hooks.py (hook core + adapters), kpr3_memory.py (skill memory)
.claude/ .codex/ .gemini/ .opencode/  per-platform hook config
scripts/             install.py, global_skills.py, skill_audit.py
tests/               fixture, answer key, grader, eval runner, unit tests
docs/                GUIDE, PLATFORMS, DECISIONS, V3, V3_2, V3_3, V2_REVIEW, REGISTRY, directives (verbatim baselines)
```

## Contributing

Change agent docs through the review, and record every shipped change in [`CHANGELOG.md`](CHANGELOG.md) (Semantic Versioning). Open questions stay in [`docs/DECISIONS.md`](docs/DECISIONS.md) until someone answers them. Report a test as passed only after it ran. Before shipping a skill change, run the unit tests and that skill's eval (`tests/run_eval.py`, `run_stick_eval.py`, `run_prove_eval.py` or `run_orders_eval.py`), and compare the scores with the last results in [`docs/V3.md`](docs/V3.md), [`docs/V3_2.md`](docs/V3_2.md) or [`docs/V3_3.md`](docs/V3_3.md).

## License

[MIT](LICENSE)
