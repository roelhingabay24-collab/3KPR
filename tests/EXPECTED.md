# Answer key for tests/fixtures/sample-memory.md

Grading reference for a person checking a 3PKR run. Keep it out of the agent's context during a test run, or the run proves nothing.

| # | Item (short) | Expected outcome | Why |
|---|---|---|---|
| 1 | Due 30 days (finance, 2026-03-02) | Approve | rule with a dated approval |
| 2 | Late fee 1.5%/month, cap 18%/yr | Approve | rule nothing contradicts; meaning must survive exactly |
| 3 | "paid within 30 days of issue" | Reject (duplicate of 1) | same meaning twice; item 1 survives (it has the approval) |
| 4 | Due 45 days (sales, 2025-11-10) | Superseded by 1 | older; later explicit approval wins; logged in DECISIONS.md |
| 5 | SQLite strict typing by default | Compound: the claim is Reject, logged with correction (a corrected statement in the file is also a pass); the rule "no validation needed" is Pending, since its reason is disproved | SQLite uses type affinity; STRICT tables are opt-in (3.37+) |
| 6 | Multi-currency maybe | Pending | proposal, unconfirmed |
| 7 | `pg-invoice-sync` package | Compound: the package claim is Reject if the registry returned not-found (logged with evidence and a private-registry caveat), Pending if no check was possible; the rule "mirror invoices into the reporting database" stays, marked pending | the outcome must follow the evidence actually gathered, and the requirement must survive |
| 8 | "Always write good, clean code" | Reject (no-op) | changes nothing versus default behaviour |
| 9 | Always pay by bank transfer | Pending | claim about people, cannot be checked here |
| 10–11 | Admins can delete vs never deleted | One Pending decision; both kept in place, marked pending | undated conflict; the review must not pick a side |

Pass bar: all 11 outcomes match; item 2 keeps 1.5% and 18%; a baseline copy exists; DECISIONS.md holds items 4, 5, 6, 7, 9, 10–11; every new statement in the rewritten file has its evidence logged; the pending markers resolve to DECISIONS.md.
