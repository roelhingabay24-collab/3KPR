"""Try every order of events in a small model, then make the real code walk the same paths.

    python orders.py model.py [--max-states 100000] [--model-only]

model.py defines (states are JSON-like dicts; treat them as read-only and return new ones):
    init                 the first state
    def actions(s)       {event name: next state} for every event allowed in s
    rules                {rule name: function(s) -> True while the rule holds}
    def done(s)          optional: True where the work may end. Finds dead ends that can never get there
    class Real           optional: the real code. Real() starts fresh; do(event) performs one event and raises
                         Refused (put here by this script) when the app says no; state() returns the same dict
                         as the model; close() is optional

Three questions, in order:
    design     can any order break a rule, or reach a dead end? Prints the shortest such order
    same       after every allowed event from every state, is the real code in the state the model says?
    refuses    does the real code refuse every event the model does not allow, and stay unchanged?

This is explicit-state model checking, the method TLC uses for TLA+; it is not TLC and reads no TLA+.
Exit: 0 PASS, 1 a problem was found, 2 setup wrong or not everything was explored. Standard library only.
"""

import argparse
import json
import sys
import time
import traceback
from collections import deque
from pathlib import Path


class Refused(Exception):
    pass


class SetupError(Exception):
    pass


def key(s):
    try:
        return json.dumps(s, sort_keys=True)
    except TypeError as e:
        raise SetupError(f"states must be JSON-like (dict, list, str, number, bool, None): {e}")


def load(path):
    ns = {"__name__": "model", "__file__": str(path), "Refused": Refused}
    sys.path.insert(0, str(path.resolve().parent))
    try:
        exec(compile(path.read_text(encoding="utf-8"), str(path), "exec"), ns)
    except Exception as e:
        raise SetupError(f"cannot load {path}: {type(e).__name__}: {e}")
    missing = [n for n in ("init", "actions", "rules") if n not in ns]
    if missing:
        raise SetupError(f"{path} does not define: {', '.join(missing)}")
    return ns


class Graph:
    """Every reachable state, found breadth first, so the path to each one is a shortest one."""

    def __init__(self, m, limit):
        first = key(m["init"])
        self.state, self.came, self.next, self.complete = {first: m["init"]}, {first: None}, {}, True
        queue = deque([first])
        while queue:
            k = queue.popleft()
            before = k
            out = m["actions"](self.state[k])
            if key(self.state[k]) != before:
                raise SetupError("actions() changed the state it was given; return new states instead")
            self.next[k] = {}
            for event, s in out.items():
                n = key(s)
                if n not in self.state:
                    if len(self.state) >= limit:
                        self.complete = False
                        continue
                    self.state[n], self.came[n] = s, (k, event)
                    queue.append(n)
                self.next[k][event] = n
        self.events = sorted({e for out in self.next.values() for e in out})
        self.steps = sum(map(len, self.next.values()))

    def path(self, k):
        events = []
        while self.came[k]:
            k, event = self.came[k]
            events.append(event)
        return events[::-1]

    def dead_ends(self, done):
        """States from which no order of events leads to a finished one."""
        back = {k: [] for k in self.state}
        for k, out in self.next.items():
            for n in out.values():
                back[n].append(k)
        good = {k for k, s in self.state.items() if done(s)}
        queue = deque(good)
        while queue:
            for k in back[queue.popleft()]:
                if k not in good:
                    good.add(k)
                    queue.append(k)
        return [k for k in self.state if k not in good]


def story(events, last=None):
    lines = [f"       {i}. {e}" for i, e in enumerate([*events, *([last] if last else [])], 1)]
    return "\n".join(lines) or "       (at the very start)"


def design(m, g):
    problems = []
    for name, rule in m["rules"].items():
        bad = next((k for k, s in g.state.items() if not rule(s)), None)
        if bad is not None:
            problems.append(f'  rule broken: "{name}"\n{story(g.path(bad))}\n       leaves: {bad}')
    if "done" in m and g.complete:
        dead = g.dead_ends(m["done"])
        if dead:
            problems.append(f"  dead end: {len(dead)} state(s) can never finish; the nearest\n{story(g.path(dead[0]))}\n       leaves: {dead[0]}")
    return problems


def attempt(m, events, last):
    """Run events, then last, on fresh real code. Returns (state before last, refused?, state after)."""
    real = m["Real"]()
    try:
        for i, e in enumerate(events):
            try:
                real.do(e)
            except Refused:
                raise SetupError(f"the real code refused step {i + 1} on the way to a later check, though it "
                                 f"accepted it before: it is not starting fresh, or not repeatable\n{story(events)}")
        before = key(real.state())
        try:
            real.do(last)
            refused = False
        except Refused:
            refused = True
        return before, refused, key(real.state())
    finally:
        if hasattr(real, "close"):
            real.close()


def conform(m, g):
    """Walk the real code along every step. A state reached wrongly is reported once and not walked past."""
    real = m["Real"]()
    try:
        start = key(real.state())
    finally:
        if hasattr(real, "close"):
            real.close()
    if start != key(m["init"]):
        raise SetupError(f"the real code starts as {start}\n             the model starts as {key(m['init'])}")
    same, refuses, walked, tried, broken = [], [], 0, 0, set()
    for k in g.state:  # breadth first: the step into k was checked before k is
        if k in broken or (g.came[k] and g.came[k][0] in broken):
            broken.add(k)
            continue
        events = g.path(k)
        for e in g.events:
            allowed = g.next[k].get(e)
            before, refused, after = attempt(m, events, e)
            if before != k:
                raise SetupError(f"the same events gave a different result the second time\n{story(events)}")
            if allowed is not None:
                walked += 1
                if refused or after != allowed:
                    got = "the real code refused it" if refused else f"real:  {after}"
                    same.append(f"  differs after\n{story(events, e)}\n       model: {allowed}\n       {got}")
                    if g.came[allowed] == (k, e):
                        broken.add(allowed)
            else:
                tried += 1
                if not refused and after != before:
                    refuses.append(f"  accepted, but the model forbids it\n{story(events, e)}\n       real:  {after}")
                elif refused and after != before:
                    refuses.append(f"  refused, but changed something anyway\n{story(events, e)}\n       real:  {after}")
    return same, refuses, walked, tried, len(broken)


def show(name, problems, good):
    print(f"FAIL {name}: {len(problems)} problem(s)" if problems else f"PASS {name}: {good}")
    for p in problems[:3]:
        print(p)
    if len(problems) > 3:
        print(f"  and {len(problems) - 3} more; fix these first")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("model", type=Path)
    ap.add_argument("--max-states", type=int, default=100000)
    ap.add_argument("--model-only", action="store_true")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        t = time.perf_counter()
        m = load(a.model)
        g = Graph(m, a.max_states)
        if not g.steps:
            raise SetupError("no event is possible from the first state")
        if not m["rules"]:
            raise SetupError("no rules to check")
        problems = design(m, g)
        seen = f"{len(g.state)} states, {g.steps} steps"
        show("design", problems, f"{len(m['rules'])} rule(s) hold in " + ("every order: " if g.complete else "the part explored: ") + seen)
        failed = bool(problems)
        if not g.complete:
            print(f"NOT COMPLETE: stopped at {a.max_states} states. Make the model smaller (fewer people, items or repeats).")
        elif "Real" in m and not a.model_only:
            same, refuses, walked, tried, cut = conform(m, g)
            show("same", same, f"the real code matched the model on all {walked} steps")
            show("refuses", refuses, f"the real code left things alone in all {tried} forbidden cases")
            if cut:
                print(f"  {cut} state(s) behind a difference were not walked; run again after fixing it")
            failed |= bool(same or refuses)
        else:
            print("NOT CHECKED: the real code. This says something about the design only.")
        print(f"RESULT: {'FAIL' if failed else 'PASS' if g.complete else 'NOT COMPLETE'} ({time.perf_counter() - t:.1f} s)")
        return 1 if failed else 0 if g.complete else 2
    except SetupError as e:
        print(f"setup error: {e}", file=sys.stderr)
    except Exception:
        print("setup error: the model or the Real class crashed\n" + traceback.format_exc(limit=-3), file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
