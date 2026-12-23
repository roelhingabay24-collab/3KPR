"""Tests for the prove-it-saved skill's script: it must catch a careless store and clear a careful one.

    python -m unittest tests.test_prove -v
"""

import contextlib
import io
import os
import shlex
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / ".claude" / "skills" / "prove-it-saved" / "scripts"))
import prove  # noqa: E402

STORES = ROOT / "tests" / "fixtures" / "stores"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "store"

    def tearDown(self):
        self.tmp.cleanup()

    def attack(self, store, *args, safe=True):
        base = " ".join(shlex.quote(Path(p).as_posix()) for p in (sys.executable, STORES / f"{store}.py", self.db))
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = prove.main(["--save", base + " add {value}", "--read", base + " list", "--file", str(self.db),
                               *(["--test-copy"] if safe else []), *args])
        return code, out.getvalue() + err.getvalue()


class Careless(Base):
    def test_simultaneous_saves_are_lost(self):
        with mock.patch.dict(os.environ, STORE_PAUSE="1"):  # so the saves overlap on a computer with few cores too
            code, out = self.attack("careless", "--only", "together", "--rounds", "3")
        self.assertEqual(code, 1, out)
        self.assertIn("FAIL together", out)

    def test_silent_length_limit_is_caught(self):
        code, out = self.attack("careless", "--only", "text")
        self.assertEqual(code, 1, out)
        self.assertIn("changed: 2,000 characters", out)  # cut to 100 characters and still "saved"

    def test_kill_in_the_middle_of_a_save_is_caught(self):
        with mock.patch.dict(os.environ, STORE_PAUSE="1"):
            code, out = self.attack("careless", "--only", "killed", "--kills", "6")
        self.assertEqual(code, 1, out)
        self.assertIn("FAIL killed", out)

    def test_wiping_a_damaged_file_is_caught(self):
        code, out = self.attack("careless", "--only", "damaged")
        self.assertEqual(code, 1, out)
        self.assertIn("FAIL damaged", out)


class KillTiming(unittest.TestCase):
    def test_kills_follow_a_computer_that_slows_down(self):
        """Saves take 1 s, later 10 s, on a fake clock: the kills must spread over the 10 s too."""
        clock, waits = [0.0], []

        class Slow:
            def save(self, item):
                clock[0] += 1 if clock[0] < 2 else 10
                return {**item, "ack": True}

            def start(self, item):
                return self

            def communicate(self, timeout=None):
                if timeout is not None:
                    waits.append(timeout)
                    raise prove.subprocess.TimeoutExpired("x", timeout)

            def kill(self):
                pass

        with mock.patch.object(prove.time, "perf_counter", lambda: clock[0]):
            made = prove.killed(Slow(), prove.Items(), mock.Mock(kills=4))
        self.assertEqual([round(w, 1) for w in waits], [0.2, 4.0, 6.0, 8.0])
        self.assertEqual(sum(bool(i.get("killed")) for i in made), 4)


class Careful(Base):
    def test_refusing_a_damaged_file_is_honest(self):
        code, out = self.attack("careful", "--only", "damaged")
        self.assertNotIn("lost:", out)

    def test_sqlite_store_passes(self):
        code, out = self.attack("careful", "--only", "together,killed,text", "--rounds", "2", "--kills", "4")
        self.assertEqual(code, 0, out)
        self.assertEqual(out.count("PASS"), 4, out)
        self.assertIn("still allows a true rate", out)


class Setup(Base):
    def test_refuses_without_test_copy_and_writes_nothing(self):
        code, out = self.attack("careless", safe=False)
        self.assertEqual(code, 2)
        self.assertIn("--test-copy", out)
        self.assertFalse(self.db.exists())

    def test_broken_commands_are_a_setup_error_not_a_verdict(self):
        for args in (["--save", "no-such-program {value}", "--read", "x"], ["--save", "python -c pass", "--read", "x"],
                     ["--save", f"{Path(sys.executable).as_posix()!r} -c pass {{value}}",
                      "--read", f"{Path(sys.executable).as_posix()!r} -c pass"]):  # says saved, stores nothing
            err = io.StringIO()
            with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(prove.main(["--test-copy", *args]), 2)
            self.assertIn("setup error", err.getvalue())

    def test_present_accepts_plain_and_json_forms_only(self):
        for shown in ('a "b" \u2192', '["a \\"b\\" \\u2192"]', '["a \\"b\\" \u2192"]'):
            self.assertTrue(prove.present('a "b" \u2192', shown), shown)
        self.assertFalse(prove.present('a "b" \u2192', 'a "b" ?'))

    def test_changed_and_lost_are_told_apart(self):
        app = prove.App("x {value}", "x")
        app.read = lambda item=None: ("k1z caf?", None)
        r = app.check([{"key": "k1z", "value": "k1z caf\u00e9", "ack": True}, {"key": "k2z", "value": "k2z", "ack": True},
                       {"key": "k3z", "value": "k3z", "ack": False}])
        self.assertEqual([[i["key"] for i in r[k]] for k in ("changed", "lost", "refused")], [["k1z"], ["k2z"], ["k3z"]])

    def test_unreadable_and_tidied_have_their_own_names(self):
        app = prove.App("x {value}", "x")
        item = {"key": "k1z", "value": "k1z  a\nb ", "ack": True}
        app.read = lambda i=None: ("- k1z a b", None)
        self.assertEqual(app.check([item])["tidied"], [item])
        app.read = lambda i=None: (None, "crashed")
        r = app.check([item])
        self.assertEqual((r["unreadable"], r["lost"], r["read_error"]), ([item], [], "crashed"))


if __name__ == "__main__":
    unittest.main()
