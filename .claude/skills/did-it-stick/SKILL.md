---
name: did-it-stick
description: Measure whether a rule, memory or hook stopped the problem it was written for, by comparing real sessions before and after it was added. Use when the user repeats an instruction you were already given ("I told you", "again"), asks whether a rule works, or before adding another rule for a known problem.
---

# Did it stick?

Writing a rule down is not evidence that it works. Compare how often the problem came up before and after the rule, then keep, fix or replace the rule on that result.

**Data:** Claude Code transcripts on this machine (`~/.claude/projects`). Claude Code deletes old ones, so history is limited. Transcripts are private: keep quotes and project names out of commits, web searches and anything shared.

## Steps

1. **Pin the rule.** Find its exact text, every file it lives in, and when it was added (`git log -S "<phrase>" -- <file>`, the memory file's date, or the user). The rule and its date come from the user or a file, never from the transcripts: a date picked where the behaviour changed always reports success. If either is missing, ask for it and stop before measuring. If two rules contradict each other, stop and ask which is in force: neither can be measured while both apply. Done when you have one rule, its location and one date.

2. **Choose the signal**, one regular expression:
   - `--match`: the user saying it again. Works for any rule.
   - `--action`: the agent breaking it, matched against `<tool name> <tool input as JSON>`. Prefer this when a break is visible in a tool call (a forbidden command, tool or path).

3. **Measure.** `<skill>` is this skill's folder:

   ```bash
   python <skill>/scripts/stick.py --since 2026-01-31 --match "regex"     # or --action "regex"
   ```

   Read every example it prints. Tighten the expression and rerun until the examples are real cases of this problem; report how many you read and how many were real. When the repeats sit in one project, measure each project on its own too (`--project <name>`). If the script exits with an error, report the error and stop: no number without data.

4. **Act on the verdict.**

   | Verdict | Meaning | Do |
   |---|---|---|
   | HELD | clearly fewer sessions with the problem | keep the rule |
   | FADED BEFORE | the drop began before the rule | say the rule gets no credit; look for what else changed |
   | NOT HOLDING | enough sessions to show a drop, and none shown | fix it (step 5) |
   | RECURRING | it came back; too few sessions for a rate | fix it (step 5) |
   | TOO EARLY | no repeat yet, but that could be chance | keep it; recheck after the number of sessions printed |
   | NO BASELINE | the problem is not in the history before the rule | say it cannot be measured |

5. **Fix the cause, not the wording by reflex.** Look at where the repeats happened (`by project`), and take the first cause that fits:
   - **Not loaded there:** the rule lives in one project or tool and the repeats are in another. Move it to a scope that covers both.
   - **Loaded but unclear:** the repeats are cases the text does not plainly cover. Reword it to name them.
   - **Loaded, clear, still broken:** more text will not help. Propose a check that runs without the model: a hook, a permission rule, a test or a linter.

   Show the change and get approval before editing user-level files or adding anything that blocks. Record the new date, since the next measurement starts there.

6. **Report** the rule, signal, both rates, verdict, cause and change. Say that a before/after comparison shows a drop, not its cause: other things changed too.
