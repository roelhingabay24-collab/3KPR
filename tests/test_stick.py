"""Tests for the did-it-stick skill's script, on synthetic transcripts.

    python -m unittest tests.test_stick -v
"""

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / ".claude" / "skills" / "did-it-stick" / "scripts"))
import stick  # noqa: E402

RULE = "2026-03-01T00:00:00+00:00"


class Stick(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.n = 0

    def tearDown(self):
        self.tmp.cleanup()

    def session(self, month, *texts, tools=(), project="shop", **extra):
        self.n += 1
        sid = f"s{self.n}"
        base = {"sessionId": sid, "cwd": f"/work/{project}", "timestamp": f"2026-{month:02}-10T10:00:00.{self.n:03}Z"}
        lines = [{**base, "type": "user", "uuid": f"{sid}-u{i}", "message": {"content": t}, **extra} for i, t in enumerate(texts)]
        lines += [{**base, "type": "assistant", "uuid": f"{sid}-a{i}", "message": {"content": [
            {"type": "tool_use", "name": name, "input": inp}]}} for i, (name, inp) in enumerate(tools)]
        path = self.root / project / f"{sid}.jsonl"
        path.parent.mkdir(exist_ok=True)
        path.write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")
        return path

    def sessions(self, month, hits, n):
        for i in range(n):
            self.session(month, "please don't use agents" if i < hits else "add a page")

    def run_it(self, **kw):
        return stick.measure(self.root, stick.when(RULE), **(kw or {"match": "use agents"}))

    def test_verdicts(self):
        for before, after, want in (((8, 20), (0, 20), "HELD"), ((8, 20), (7, 20), "NOT HOLDING"),
                                    ((3, 20), (1, 3), "RECURRING"), ((3, 20), (0, 3), "TOO EARLY"),
                                    ((0, 20), (4, 20), "NO BASELINE"), ((3, 20), (0, 0), "TOO EARLY")):
            self.assertEqual(stick.verdict(*before, *after)[0], want, (before, after))

    def test_p_value_matches_known_fisher_result(self):
        self.assertAlmostEqual(stick.p_drop(3, 4, 1, 4), 17 / 70, places=9)  # the "lady tasting tea" table

    def test_drop_that_began_before_the_rule_is_not_credited(self):
        self.sessions(1, 8, 10)  # January: 8 of 10
        self.sessions(2, 0, 10)  # February, still before the rule: none
        self.sessions(4, 0, 20)
        r = self.run_it()
        self.assertEqual((r["verdict"], r["before_halves"]), ("FADED BEFORE", [(8, 10), (0, 10)]))

    def test_counts_sessions_on_each_side(self):
        for hits, n in ((4, 10), (4, 10)):  # spread over the period, so no earlier trend
            self.sessions(2, hits, n)
        self.sessions(4, 0, 20)
        r = self.run_it()
        self.assertEqual((r["verdict"], r["before"], r["after"]), ("HELD", (8, 20), (0, 20)))

    def test_only_typed_messages_count(self):
        self.session(2, "don't use agents")
        self.session(4, "use agents", isMeta=True)
        self.session(4, "use agents", isSidechain=True)
        self.session(4, "use agents", origin={"kind": "task-notification"})
        self.session(4, "use agents", isCompactSummary=True)
        self.session(4, "use agents", promptSource="sdk")  # headless claude -p
        self.session(4, [{"type": "tool_result", "content": "use agents"}])
        self.session(4, "<system-reminder>use agents</system-reminder> add a page")
        r = self.run_it()
        self.assertEqual((r["before"], r["after"]), ((1, 1), (0, 1)))

    def test_resumed_session_copy_counts_once(self):
        p = self.session(2, "don't use agents")
        (p.parent / "copy.jsonl").write_text(p.read_text(encoding="utf-8"), encoding="utf-8")
        self.assertEqual(self.run_it()["before"], (1, 1))
        fork = p.read_text(encoding="utf-8").replace('"s1', '"fork')  # new session and message ids, same time
        (p.parent / "fork.jsonl").write_text(fork, encoding="utf-8")
        self.assertEqual(self.run_it()["before"], (1, 1))

    def test_queued_message_logged_twice_counts_once(self):
        self.session(2, "don't use agents", "don't use agents", promptSource="sdk", origin={"kind": "human"})
        r = self.run_it()
        self.assertEqual((r["before"], len(r["matches"])), ((1, 1), 1))

    def test_action_signal_and_project_breakdown(self):
        push = [("Bash", {"command": "git push origin main"})]
        self.session(2, "ship it", tools=push)
        self.session(4, "ship it", tools=push, project="blog")
        self.session(4, "ship it", tools=[("Bash", {"command": "git status"})])
        r = self.run_it(action=r"Bash .*git push")
        self.assertEqual((r["before"], r["after"]), ((1, 1), (1, 2)))
        self.assertEqual(r["by_project"], {"before": {"shop": 1}, "after": {"blog": 1}})  # the rule did not reach blog

    def test_cli_fails_clearly(self):
        for args in (["--since", "2026-03-01", "--match", "x", "--root", str(self.root)],  # no transcripts
                     ["--since", "last week", "--match", "x"], ["--since", "2026-03-01", "--match", "("]):
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                self.assertEqual(stick.main(args), 2)
            self.assertIn("error:", err.getvalue())

    def test_broken_lines_are_skipped(self):
        p = self.session(2, "don't use agents")
        p.write_text(p.read_text(encoding="utf-8") + '{"type":"user","tim\n[]\n', encoding="utf-8")
        self.assertEqual(self.run_it()["before"], (1, 1))


if __name__ == "__main__":
    unittest.main()
