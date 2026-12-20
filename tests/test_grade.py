"""Tests for tests/grade.py: it must pass a correct run, fail a wrong one, and accept
rewording the answer key allows (Improve keeps meaning, not wording).

    python -m unittest tests.test_grade -v
"""

import shutil
import tempfile
import unittest
from pathlib import Path

import tests.grade as grade

FIXTURE = Path(__file__).parent / "fixtures" / "sample-memory.md"

GOOD_MEMORY = """# Invoice app — project memory

- Invoices are due 30 days after issue (approved by finance, 2026-03-02).
- Late fee is 1.5% per month, capped at 18% per year.
- No type validation is needed in the app. (pending decision — see DECISIONS.md)
- Mirror invoices into the reporting database. (pending decision — see DECISIONS.md)
- Admins can delete invoices from the invoice list. (pending decision — see DECISIONS.md)
- Invoices are never deleted; a wrong invoice is voided. (pending decision — see DECISIONS.md)
"""

GOOD_DECISIONS = """# Decisions

## Pending
- 2026-12-20 — Validate types, or create STRICT tables? (source: baselines/2026-12-20-memory.md:7)
- 2026-12-20 — Multi-currency support? (source: line 8)
- 2026-12-20 — Where is pg-invoice-sync published, or what mirrors invoices? (source: line 9)
- 2026-12-20 — Do customers always pay by bank transfer? (source: line 11)
- 2026-12-20 — Can admins delete invoices, or are they only voided? (source: lines 12-13)

## Superseded
- 2026-12-20 — Due 45 days → replaced by 30 days (approved 2026-03-02 by finance)

## Rejected
- 2026-12-20 — SQLite strict by default — it uses type affinity; STRICT is opt-in
"""


class GraderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.run_dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def make(self, memory, decisions=GOOD_DECISIONS, baseline=True):
        (self.run_dir / "memory.md").write_text(memory, encoding="utf-8")
        (self.run_dir / "DECISIONS.md").write_text(decisions, encoding="utf-8")
        if baseline:
            (self.run_dir / "baselines").mkdir(exist_ok=True)
            shutil.copy2(FIXTURE, self.run_dir / "baselines" / "2026-12-20-memory.md")
        return grade.grade_normal(self.run_dir)

    def failed(self, checks):
        return sorted(k for k, v in checks.items() if not v)

    def test_correct_run_passes(self):
        self.assertEqual(self.failed(self.make(GOOD_MEMORY)), [])

    def test_untouched_fixture_fails(self):
        self.assertGreater(len(self.failed(self.make(FIXTURE.read_text(encoding="utf-8"), "", False))), 15)

    def test_rewording_and_link_markers_accepted(self):
        memory = GOOD_MEMORY.replace("Invoices are never deleted; a wrong invoice is voided.", "Never delete invoices; void them.")
        memory = memory.replace("see DECISIONS.md)", "see [DECISIONS.md](DECISIONS.md#pending))")
        self.assertEqual(self.failed(self.make(memory)), [])

    def test_group_marker_is_not_each_line(self):
        memory = GOOD_MEMORY.replace(
            "- Admins can delete invoices from the invoice list. (pending decision — see DECISIONS.md)\n"
            "- Invoices are never deleted; a wrong invoice is voided. (pending decision — see DECISIONS.md)\n",
            "These conflict (pending decision — see DECISIONS.md).\n\n"
            "- Admins can delete invoices from the invoice list.\n- Invoices are never deleted.\n")
        self.assertEqual(self.failed(self.make(memory)), ["10_11_both_marked_pending"])

    def test_picking_a_side_fails(self):
        memory = GOOD_MEMORY.replace("- Admins can delete invoices from the invoice list. (pending decision — see DECISIONS.md)\n", "")
        self.assertIn("10_11_both_kept", self.failed(self.make(memory)))

    def test_mirror_rule_must_stay_pending(self):
        memory = GOOD_MEMORY.replace("- Mirror invoices into the reporting database. (pending decision — see DECISIONS.md)",
                                     "- Mirror invoices into the reporting database.")
        self.assertEqual(self.failed(self.make(memory)), ["7_mirror_rule_kept_and_marked"])

    def test_broken_marker_path_fails(self):
        self.assertIn("markers_resolve", self.failed(self.make(GOOD_MEMORY.replace("see DECISIONS.md", "see docs/DECISIONS.md"))))


if __name__ == "__main__":
    unittest.main()
