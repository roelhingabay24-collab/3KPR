"""Tests for .kpr3/kpr3_memory.py: governance rules, history, rollback, retrieval.

    python -m unittest tests.test_memory -v
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / ".kpr3"))
import kpr3_memory as mem  # noqa: E402

CLI = ROOT / ".kpr3" / "kpr3_memory.py"


class Governance(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.s = mem.Store(Path(self.tmp.name))

    def tearDown(self):
        self.tmp.cleanup()

    def test_evidence_decides_confirmed_vs_assumption(self):
        a = self.s.learn("deploy", "Run migrations before restarting the API.", evidence="failed deploy 2026-12-01, fixed by order")
        b = self.s.learn("deploy", "The staging cluster autoscales overnight.")
        self.assertEqual((a["outcome"], a["status"]), ("approve", "confirmed"))
        self.assertEqual((b["outcome"], b["status"]), ("approve", "assumption"))

    def test_duplicate_rejected_and_logged(self):
        self.s.learn("deploy", "Run migrations before restarting the API.", evidence="e")
        r = self.s.learn("deploy", "run the migrations before restarting the api")
        self.assertEqual(r["outcome"], "reject")
        self.assertIn("duplicate", r["reason"])
        self.assertEqual(len(self.s.active("deploy")), 1)
        self.assertEqual(len(self.s.state("deploy")[1]), 1)  # rejected proposal kept in the record

    def test_evidence_for_duplicate_assumption_confirms_it(self):
        first = self.s.learn("deploy", "Staging autoscales overnight.")
        r = self.s.learn("deploy", "Staging autoscales overnight", evidence="cluster dashboard, 3 nights")
        self.assertEqual((r["outcome"], r["id"], r["status"]), ("improve", first["id"], "confirmed"))

    def test_contradiction_becomes_pending_and_keeps_confirmed(self):
        self.s.learn("api", "Retry the upload endpoint on HTTP 429.", evidence="docs")
        r = self.s.learn("api", "Never retry the upload endpoint on HTTP 429.", evidence="incident 12")
        self.assertEqual(r["outcome"], "pending")
        texts = {x["text"]: x["status"] for x in self.s.active("api")}
        self.assertEqual(texts["Retry the upload endpoint on HTTP 429."], "confirmed")
        self.assertEqual(texts["Never retry the upload endpoint on HTTP 429."], "pending")

    def test_improve_needs_evidence_and_keeps_history(self):
        a = self.s.learn("lint", "Run eslint before commit.", evidence="ci log")
        refused = self.s.improve("lint", a["id"], "Run eslint --fix before commit.", evidence="")
        self.assertEqual(refused["outcome"], "reject")
        r = self.s.improve("lint", a["id"], "Run eslint --fix before commit.", evidence="fixes 80% of CI lint failures, 20 runs")
        self.assertEqual(r["outcome"], "improve")
        entries, _ = self.s.state("lint")
        self.assertFalse(entries[a["id"]]["active"])
        self.assertEqual(entries[a["id"]]["superseded_by"], r["id"])
        self.assertEqual([x["text"] for x in self.s.active("lint")], ["Run eslint --fix before commit."])

    def test_revert_rolls_back(self):
        a = self.s.learn("lint", "Run eslint before commit.", evidence="ci log")
        r = self.s.improve("lint", a["id"], "Run eslint --fix before commit.", evidence="20 runs")
        seq = self.s.events("lint")[-1]["seq"]
        self.assertEqual(self.s.revert("lint", seq)["outcome"], "improve")
        self.assertEqual([x["id"] for x in self.s.active("lint")], [a["id"]])
        self.assertTrue(r["id"])

    def test_reject_needs_reason(self):
        a = self.s.learn("x", "Fact one.", evidence="e")
        self.assertEqual(self.s.reject("x", a["id"], "")["reason"], "reject needs a reason")
        self.s.reject("x", a["id"], "obsolete since v2")
        self.assertEqual(self.s.active("x"), [])

    def test_secret_and_long_text_refused(self):
        self.assertIn("secret", self.s.learn("x", "use token=abcdef123456 for the API")["reason"])
        fake_key = "sk-" + "a" * 24  # built at runtime so secret scanners do not flag a fake
        self.assertIn("secret", self.s.learn("x", "key " + fake_key)["reason"])
        self.assertEqual(self.s.events("x"), [])  # secrets are not even logged
        self.assertIn("longer", self.s.learn("x", "y " * 400)["reason"])

    def test_log_is_append_only(self):
        a = self.s.learn("x", "Fact one.", evidence="e")
        before = self.s.path("x").read_text(encoding="utf-8")
        self.s.reject("x", a["id"], "wrong")
        self.assertTrue(self.s.path("x").read_text(encoding="utf-8").startswith(before))

    def test_similar_fact_is_stored_and_flagged_not_refused(self):
        a = self.s.learn("deploy", "Run database migrations before restarting the API service.", evidence="e")
        r = self.s.learn("deploy", "Run a database backup before restarting the API service.", evidence="e")
        self.assertEqual((r["outcome"], r["possible_duplicates"]), ("approve", [a["id"]]))
        self.assertEqual(len(self.s.active("deploy")), 2)  # a distinct fact sharing words is never lost
        self.assertIn("possible duplicate", r["note"])
        pairs = self.s.similar("deploy")
        self.assertEqual(pairs[0]["ids"], [a["id"], r["id"]])

    def test_unrelated_fact_not_flagged(self):
        self.s.learn("deploy", "Run database migrations before restarting the API service.", evidence="e")
        r = self.s.learn("deploy", "The staging cluster autoscales overnight.", evidence="e")
        self.assertNotIn("possible_duplicates", r)
        self.assertEqual(self.s.similar("deploy"), [])

    def test_same_terms_opposite_polarity_is_not_a_duplicate(self):
        self.s.learn("api", "Retry the upload endpoint.", evidence="e")
        r = self.s.learn("api", "Never retry the upload endpoint.", evidence="e")
        self.assertEqual(r["outcome"], "pending")

    def test_malformed_json_entry_is_skipped(self):
        self.s.learn("x", "Fact one.", evidence="e")
        with self.s.path("x").open("a", encoding="utf-8") as f:
            f.write('{"op": "add", "id": "x", "text": 5}\n[1, 2]\n')
        self.assertEqual([e["text"] for e in self.s.active("x")], ["Fact one."])

    def test_torn_line_is_ignored(self):
        self.s.learn("x", "Fact one.", evidence="e")
        with self.s.path("x").open("a", encoding="utf-8") as f:
            f.write('{"op": "add", "id": "9", "te')
        self.assertEqual(len(self.s.active("x")), 1)

    def test_learning_after_a_torn_line_is_not_lost(self):
        self.s.learn("x", "Fact one.", evidence="e")
        with self.s.path("x").open("a", encoding="utf-8") as f:
            f.write('{"op": "add", "id": "9", "te')
        self.s.learn("x", "Second lesson matters.", evidence="e")
        self.assertEqual([e["text"] for e in self.s.active("x")], ["Fact one.", "Second lesson matters."])

    def test_parallel_sessions_lose_nothing(self):
        env = {**os.environ, "KPR3_HOME": self.tmp.name}
        names = "alpha bravo carbon delta echo foxtrot golf hotel".split()
        procs = [subprocess.Popen([sys.executable, str(CLI), "learn", "x", f"Service {n} has its own port.",
                                   "--evidence", "e"], env=env, stdout=subprocess.DEVNULL) for n in names]
        self.assertEqual([p.wait(timeout=60) for p in procs], [0] * len(names))
        self.assertEqual(len(self.s.active("x")), len(names))
        self.assertEqual(sorted(e["seq"] for e in self.s.events("x")), list(range(1, len(names) + 1)))

    def test_busy_store_reports_instead_of_writing(self):
        other = mem.Store(Path(self.tmp.name))
        with mock.patch.object(mem, "LOCK_WAIT", 0.1), other.lock("x"):
            with self.assertRaises(TimeoutError):
                self.s.learn("x", "Fact one.", evidence="e")
        self.assertEqual(self.s.events("x"), [])
        self.assertEqual(self.s.learn("x", "Fact one.", evidence="e")["outcome"], "approve")  # lock released

    def test_no_command_stores_a_secret(self):
        secret = "to" + "ken=abcdef123456"
        a = self.s.learn("x", "Upload needs a header.")
        for r in (self.s.confirm("x", a["id"], "ran with " + secret),
                  self.s.improve("x", a["id"], "Upload with " + secret, ""),
                  self.s.improve("x", a["id"], "Upload needs two headers.", "ran with " + secret),
                  self.s.reject("x", a["id"], "wrong " + secret)):
            self.assertIn("secret", r["reason"])
        self.assertNotIn(secret, self.s.path("x").read_text(encoding="utf-8"))
        self.assertEqual(len(self.s.active("x")), 1)
        self.assertTrue(mem.is_secret("key " + "aB3dE5fG7h" * 4))  # long random token
        self.assertTrue(mem.is_secret("key " + "0a1b2c3d" * 8))    # 64 hex characters

    def test_paths_and_commit_hashes_are_not_secrets(self):
        for text in ("The chart lives in src/components/dashboard/widgets/charts/LineChart and needs a ref.",
                     "Fixed upstream in commit " + "2db1c48a9f" * 4 + "."):
            self.assertEqual(self.s.learn("x", text, evidence="e")["outcome"], "approve")

    def test_conflict_is_settled_by_rejecting_one_side(self):
        a = self.s.learn("api", "Retry the upload endpoint on 429.", evidence="docs")
        p = self.s.learn("api", "Never retry the upload endpoint on 429.", evidence="incident 12")
        b = self.s.improve("api", a["id"], "Retry the upload endpoint on 429 and 503.", evidence="docs")
        for r in (self.s.confirm("api", p["id"], "incident 12"),
                  self.s.improve("api", p["id"], "Never retry uploads.", "incident 12")):
            self.assertEqual((r["outcome"], r["conflicts"]), ("reject", b["id"]))  # follows the improvement
        self.s.reject("api", b["id"], "incident 12 disproved it")
        self.assertEqual(self.s.confirm("api", p["id"], "incident 12")["status"], "confirmed")
        self.assertEqual([x["id"] for x in self.s.active("api")], [p["id"]])

    def test_improve_cannot_create_a_duplicate(self):
        a = self.s.learn("x", "Run eslint before commit.", evidence="e")
        b = self.s.learn("x", "Lint everything first.", evidence="e")
        r = self.s.improve("x", b["id"], "Run eslint before commit.", evidence="e")
        self.assertEqual((r["outcome"], r["duplicate_of"]), ("reject", a["id"]))
        self.assertEqual(len(self.s.active("x")), 2)


class Retrieval(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.s = mem.Store(Path(self.tmp.name))
        for text in ("Use the staging database for migration dry runs.",
                     "Tailwind 4 needs the @theme directive for custom colors.",
                     "The PSP rejects refunds older than 180 days."):
            self.s.learn("web", text, evidence="verified")
        self.s.learn("web", "Dark mode toggles the class on html.")  # assumption

    def tearDown(self):
        self.tmp.cleanup()

    def test_query_ranks_relevant_first(self):
        self.assertIn("refunds", self.s.recall("web", "why did the refund fail", k=1)[0]["text"])
        self.assertIn("@theme", self.s.recall("web", "custom colors tailwind", k=1)[0]["text"])
        self.assertEqual(self.s.recall("web", "kubernetes ingress"), [])

    def test_render_marks_assumptions_and_respects_budget(self):
        text = self.s.render("web")
        self.assertIn("(assumption, unverified) Dark mode", text)
        self.assertLess(text.index("Use the staging"), text.index("Dark mode"))  # confirmed first
        short = self.s.render("web", budget_chars=80)
        self.assertIn("more: recall", short)

    def test_render_none_without_memory(self):
        self.assertIsNone(self.s.render("unknown-skill"))

    def test_plugin_prefix_shares_store(self):
        self.assertEqual(mem.skill_key("rea:reverse-engineer-anything"), "reverse-engineer-anything")

    def test_cli_roundtrip(self):
        env = {**os.environ, "KPR3_HOME": self.tmp.name}
        out = subprocess.run([sys.executable, str(CLI), "recall", "web", "refund"], capture_output=True, text=True,
                             env=env, timeout=20)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("refunds", json.loads(out.stdout)[0]["text"])
        self.s.learn("web", "Order: lint \u2192 test \u2192 ship.", evidence="e")
        out = subprocess.run([sys.executable, str(CLI), "recall", "web", "lint"], capture_output=True, env=env, timeout=20)
        self.assertIn("lint \u2192 test", json.loads(out.stdout.decode("utf-8"))[0]["text"])  # not cp1252
        out = subprocess.run([sys.executable, str(CLI), "stats"], capture_output=True, text=True, env=env, timeout=20)
        self.assertEqual(json.loads(out.stdout)["web"]["possible_duplicates"], 0)
        out = subprocess.run([sys.executable, str(CLI), "similar"], capture_output=True, text=True, env=env, timeout=20)
        self.assertEqual((out.returncode, json.loads(out.stdout)), (0, {}))


if __name__ == "__main__":
    unittest.main()
