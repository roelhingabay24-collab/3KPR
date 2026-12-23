---
name: every-order
description: Find bugs that appear only when events happen in an unlucky order, by exploring every order in a small model and replaying each one on the real code. Use for approvals, payments, bookings, retries, permissions and other multi-step or multi-user workflows, for "it happens sometimes" bugs, or when asked for TLA+, TLC, Lean, model checking or a formal proof.
---

# Every order

Tests try the orders someone thought of. A **model** (a small description of what should happen) lets a script try them all. The model alone proves nothing about the app, so every path is then **replayed** on the real code.

For a calculation (splitting a bill, rounding, tax) there is no order to explore: read [LEAN.md](LEAN.md) instead.

## Steps

1. **Write the rules down** from the request, the docs or the user, one sentence each: "never refund more than was paid". Take them from what is wanted, not from what the code does, or the model will repeat the code's mistake. If two rules contradict each other, or the wanted behaviour is unknown, ask before modelling. Done when each rule could be judged true or false by looking at one state.

2. **Write `model.py`** in the project's test folder. `--help` on the script lists every name it can define:

   ```python
   init = {"left": 100, "closed": False}

   def actions(s):                      # every event allowed in s, and the state it leads to
       out = {}
       if not s["closed"]:
           out["close"] = {**s, "closed": True}
           if s["left"] >= 60:
               out["refund 60"] = {**s, "left": s["left"] - 60}
       return out

   rules = {"never refund more than was paid": lambda s: s["left"] >= 0}

   def done(s): return s["closed"]      # finds dead ends

   class Real:                          # the real code, on a fresh test store each time
       def __init__(self): ...
       def do(self, event): ...         # raise Refused when the app says no
       def state(self): ...             # the same shape as the model's state, read from the app
   ```

   Two people, two items and one retry are enough for most ordering bugs. Split an event wherever another person can get in between: "opens the page" and "presses refund" are two events. `state()` reads the app's own store; it never computes what the answer should be.

3. **Run it.** `<skill>` is this skill's folder:

   ```bash
   python <skill>/scripts/orders.py model.py
   ```

   | Result | Meaning |
   |---|---|
   | FAIL design | the plan itself is wrong, whoever codes it; the numbered story is the shortest way to break it. Settle the design first |
   | FAIL same | the code does something else than the model after an allowed event |
   | FAIL refuses | the code accepts an event that should be impossible |
   | exit 2 | setup wrong, or too many states: nothing is proven yet |

   For each `same` or `refuses` failure, decide from the rules which side is wrong. Changing the model to match the code needs a reason from step 1.

4. **Check the checker.** Break one rule on purpose in a copy of the model or the code and see it fail. A check that cannot fail proves nothing.

5. **Fix and keep it.** Fix the cause so that every existing call still works unchanged. When a rule can only be kept by changing how the code is called, leave that part unfixed, show its story and the change it needs, and ask. Run again until the rest passes, and add the shortest failing story to the project's tests.

6. **Report** the rules checked, the size explored ("2 people, 1 order: 14 states, 23 steps, all replayed"), each failing story in plain words, the fix, and the limits: larger sizes were not explored, and two events inside the same instant were not (a store under simultaneous saves is a job for `prove-it-saved`). Say "checked every order up to this size", not "proven correct".

If the user wants TLA+ itself, write the same rules as a `.tla` file and run TLC when Java and `tla2tools.jar` are present; still do step 3, since TLC checks the design and not the code. `orders.py` uses TLC's method but is not TLC: name the tool that really ran.
