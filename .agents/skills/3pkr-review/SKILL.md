---
name: 3pkr-review
description: Review an agent doc item by item (CLAUDE.md, AGENTS.md, GEMINI.md, SKILL.md, memory file, project doc) - keep confirmed rules, remove false or duplicate content, log open questions in DECISIONS.md. Use after such a file is created or changed, to clean one up, or when the user says 3PKR or 3KPR. For how to write the doc, use writing-for-agents.
---

# 3PKR review

**Target:** the file(s) the user names. With none named, use the agent docs changed in this task; with none changed, ask which file.

**Records folder:** `docs/` at the project root, unless the user names another (e.g. `records=tests/sandbox`). Decisions go to `<records>/DECISIONS.md`; baselines to `<records>/baselines/`.

## Item kinds

Every content item is a rule or a claim, and the kind decides what counts as evidence. Test: if the project could make it true by deciding, it is a rule; if it is true or false whatever the project decides, it is a claim.

- **Rule** — prescriptive: what the project does, requires, or decides (business rules, workflows, conventions, architecture decisions). The document itself is its authority. A rule nothing contradicts is in force, unless its stated reason, or the means it names (a package, tool, or service), is a disproved claim; then it is Pending: the requirement stays, the means does not, and the Pending entry lists any maintained alternatives found, with sources, without adopting one.
- **Claim** — descriptive: what is true about the world, tools, libraries, versions, or people outside the document. It needs evidence from the environment or a primary source.
- **Structure** — headings and pointers. Approve if they still fit and resolve.

A line that carries both a claim and a rule is **compound**: split it and classify each part, so rejecting the claim never drops the rule.

An **explicit approval** is a dated statement naming who approved or agreed (e.g. "approved by finance, 2026-03-02").

## Steps

1. **Read** the whole target, plus any file it points to that bears on its claims. If a target cannot be read, report the path and error and stop. Done when you can list every item (heading, rule, claim, step, pointer) with its kind.

2. **Classify** every item with one outcome and a one-line reason:

   | Outcome | Use for |
   |---|---|
   | Approve | a rule nothing contradicts; a claim verified by evidence; a heading or structure that still fits; history needed for traceability |
   | Improve | meaning kept, wording / order / structure / token cost changed; a merge of duplicates; the corrected statement that replaces a Rejected claim (its evidence goes in the Rejected entry) |
   | Reject | a claim disproved by evidence; a duplicate (keep the copy with the strongest source, i.e. an approval or a date); a no-op instruction (the model already does it by default); irrelevant content; an unneeded dependency |
   | Superseded | a rule replaced by a later explicit approval |
   | Pending | a claim that cannot be checked here; a proposal not yet accepted; a conflict the evidence cannot settle; a rule whose stated reason or named means is disproved |

   - **Verify** each claim against the environment (files, installed tools, `--help`, package registries) or primary documentation, including official web docs. Absence counts as evidence only where the thing would have to be: a package missing from the configured registry (project config first, then user config) is Reject, with the evidence and a note of where else it could live (e.g. a private registry).
   - **Conflicts:** the later explicit approval wins and the other rule is Superseded. With no approval or date to decide, both become one Pending decision for the user, kept in place and marked pending.
   - Length alone never makes an item Reject.

   Done when every item has a kind, an outcome, and a reason.

3. **Baseline.** If the project is under git and the target has no uncommitted changes, the last commit is the baseline. Otherwise copy the target to `<records>/baselines/<YYYY-MM-DD>-<filename>` before editing.

4. **Apply.**
   - Rewrite the target: Approve items keep their exact meaning, Improve items take their new form, Reject and Superseded items leave it. Every new statement is backed by evidence cited in DECISIONS.md.
   - Pending claims and proposals leave the target, so the agent stops treating them as fact. Pending rules stay, each with `(pending decision — see <path from the target to DECISIONS.md>)` appended to the end of that rule's line, so behaviour does not change silently.
   - Add an entry to `<records>/DECISIONS.md` under the matching heading (create the file from the format below if absent): every Pending item, every Superseded rule with what replaced it, every Rejected claim with its evidence or correction. Duplicates and no-ops need no entry; the baseline keeps them. Cite sources by **baseline** location (the baseline file path relative to DECISIONS.md, or the commit hash, plus line), since the rewrite moves lines.

5. **Validate.** Diff the target against the baseline. Check that every Approve item's meaning is present, every new statement has its evidence logged, and every pointer and pending marker resolves from where it sits. For a SKILL.md, also test behaviour: write the expected result for each of four cases (a normal input, a missing or ambiguous input, a contradictory requirement, a failure with recovery), then run each case through a fresh subagent given only the skill path and scratch copies of the inputs, and compare. Done when every check has an observed result; if one fails, fix the cause and re-run, or restore the baseline.

6. **Report.** If every item was Approve, say so in one line. Otherwise: the outcome table (item → kind → outcome → reason), files changed, checks run with results, and the Pending decisions awaiting the user.

## DECISIONS.md format

The date on each entry is the day it was logged.

```markdown
# Decisions

## Pending
- <YYYY-MM-DD> — <question for the user> (source: <baseline and line, or person>)

## Superseded
- <YYYY-MM-DD> — <old rule> → replaced by <new rule> (approved <date> by <who>; source: <baseline and line>)

## Rejected
- <YYYY-MM-DD> — <claim> — <evidence or correction> (source: <baseline and line>)
```
