---
name: prove-it-saved
description: Prove that data an app says it saved is really there, by attacking a running test copy with simultaneous saves, crashes mid-save and difficult text, then reading everything back. Use when saved data goes missing or changes, after writing or changing code that stores data, or before trusting a store with real data.
---

# Prove it saved

A save has two parts: what the app **said** (acknowledged) and what a later read **finds**. Every acknowledged item that a read cannot find is lost data. An honest refusal is not a defect.

## Steps

1. **Get a test copy.** The attack writes junk and kills processes. Point it at a scratch folder, a test database or a disposable account, and confirm from the config or environment that real data is out of reach. If you cannot confirm that, stop and ask. Done when you can name where the junk will land.

2. **Write two commands**: one that saves one item, one that prints what is stored. Use the same entry point a user's save goes through (CLI, HTTP endpoint, function), so its real checks and locks run. The save must exit non-zero when the app refuses or errors; for HTTP use `curl --fail-with-body`. If the app reports refusal only in its output, pass `--ack` with a pattern that matches success alone. The read must print plain text or JSON, not HTML. Name the program itself (`node cli.js`), not a wrapper such as `npm run`, or the kill hits the wrapper and the save finishes anyway.

3. **Attack.** `<skill>` is this skill's folder:

   ```bash
   python <skill>/scripts/prove.py --test-copy --save "node cli.js add {value}" --read "node cli.js list" [--file data/items.json]
   ```

   `{value}` is the item; `{key}` is a unique id if the app needs one. `--file` names the store when it is a plain file, and adds the damaged-file attack. `--help` lists the rest. Exit 0 is PASS, 1 is FAIL, 2 means the setup is wrong: fix the commands, since nothing has been proven yet.

   For a server, killing `curl` only drops the client. To test a crash there, stop and restart the test server yourself during a `--only together` run and pass `--settle` long enough for it to come back.

4. **Read each failure at its cause.**

   | Attack that fails | Look for |
   |---|---|
   | together | read, change, write back without a lock or transaction; ids taken from a count or maximum |
   | killed | writing over the file in place; success reported before the write finishes |
   | text | wrong encoding, unescaped input, a silent length limit; `unreadable` means one item broke the whole listing |
   | damaged | appending after a half-written line; an unreadable file treated as empty |

   Reproduce it once by hand before changing code. Fix the cause in the app: a transaction or lock, write to a temporary file then rename, explicit UTF-8, or an honest error.

5. **Prove the fix.** Run the same command again, then add the failing case to the project's own tests. Done when the attack passes and the new test fails on the old code.

6. **Report** what was attacked, how many saves were acknowledged and how many were lost per attack, the cause, the fix, and what was not tested. "0 lost" in a sample is not "never": quote the upper limit the script prints. Killing a process does not simulate a power cut.
