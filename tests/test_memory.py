"""Tests for .kpr3/kpr3_memory.py: governance rules, history, rollback, retrieval.

    python -m unittest tests.test_memory -v
"""

import json
import subprocess
import sys
import tempfile
import unittest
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
        env = {**__import__("os").environ, "KPR3_HOME": self.tmp.name}
        out = subprocess.run([sys.executable, str(CLI), "recall", "web", "refund"], capture_output=True, text=True,
                             env=env, timeout=20)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("refunds", json.loads(out.stdout)[0]["text"])
        out = subprocess.run([sys.executable, str(CLI), "stats"], capture_output=True, text=True, env=env, timeout=20)
        self.assertEqual(json.loads(out.stdout)["web"]["possible_duplicates"], 0)
        out = subprocess.run([sys.executable, str(CLI), "similar"], capture_output=True, text=True, env=env, timeout=20)
        self.assertEqual((out.returncode, json.loads(out.stdout)), (0, {}))


if __name__ == "__main__":
    unittest.main()
