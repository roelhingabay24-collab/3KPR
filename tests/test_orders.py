"""Tests for the every-order skill's script.

    python -m unittest tests.test_orders -v
"""

import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / ".claude" / "skills" / "every-order" / "scripts"))
import orders  # noqa: E402

SHOP = ROOT / "tests" / "fixtures" / "orders" / "model.py"
COUNTER = '''
init = {"n": 0}
def actions(s): return {"add": {"n": s["n"] + 1}} if s["n"] < 3 else {}
rules = {"small": lambda s: s["n"] < 9}
class Real:
    def __init__(self): self.n = 0
    def do(self, e):
        if self.n >= 3: raise Refused
        self.n += 1
    def state(self): return {"n": self.n}
'''


def run(path, *args, **env):
    out, err = io.StringIO(), io.StringIO()
    with mock.patch.dict(os.environ, env), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = orders.main([str(path), *args])
    return code, out.getvalue() + err.getvalue()


class Shop(unittest.TestCase):
    def test_sound_design_and_code_pass_all_three(self):
        code, out = run(SHOP)
        self.assertEqual(code, 0, out)
        for part in ("design", "same", "refuses"):
            self.assertIn(f"PASS {part}", out)

    def test_design_flaw_gives_the_shortest_order(self):
        code, out = run(SHOP, "--model-only", DESIGN="stale")
        self.assertEqual(code, 1, out)
        steps = [line for line in out.split("leaves")[0].splitlines() if line.strip()[:1].isdigit()]
        self.assertEqual(len(steps), 4, out)  # both open, then both refund: nothing shorter breaks it

    def test_sound_design_wrong_code_is_caught(self):
        code, out = run(SHOP, APP="careless")
        self.assertEqual(code, 1, out)
        self.assertIn("PASS design", out)  # checking only the model would have stopped here, satisfied
        self.assertIn("FAIL same", out)


class Small(unittest.TestCase):
    def model(self, text, *args):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "m.py"
            p.write_text(text, encoding="utf-8")
            return run(p, *args)

    def test_counts_every_state_and_step(self):
        code, out = self.model(COUNTER)
        self.assertEqual(code, 0, out)
        self.assertIn("4 states, 3 steps", out)
        self.assertIn("all 3 steps", out)
        self.assertIn("all 1 forbidden", out)

    def test_code_that_accepts_a_forbidden_event(self):
        code, out = self.model(COUNTER.replace("if self.n >= 3: raise Refused", "pass"))
        self.assertEqual(code, 1, out)
        self.assertIn("FAIL refuses", out)

    def test_dead_end(self):
        code, out = self.model(COUNTER + '\ndef done(s): return s["n"] == 2\n')
        self.assertEqual(code, 1, out)
        self.assertIn("dead end: 1", out)

    def test_too_large_is_never_a_pass(self):
        code, out = self.model(COUNTER.replace("< 3", "< 10**9").replace("< 9", "< 10**10"), "--max-states", "50")
        self.assertEqual(code, 2, out)
        self.assertIn("NOT COMPLETE", out)

    def test_setup_mistakes_are_not_verdicts(self):
        shared = COUNTER.replace("def __init__(self): self.n = 0", "n = 0").replace("self.n += 1", "Real.n += 1")
        for text in ("init = {}", "syntax error", COUNTER.replace('"n": 0', '"n": 5', 1), shared,
                     COUNTER.replace('return {"add"', 's["x"] = 1; return {"add"')):
            code, out = self.model(text)
            self.assertEqual(code, 2, text + out)
            self.assertIn("setup error", out)


if __name__ == "__main__":
    unittest.main()
