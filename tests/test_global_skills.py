"""Tests for scripts/global_skills.py in a temporary home folder (KPR3_USER_HOME).

    python -m unittest tests.test_global_skills -v
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "global_skills.py"
sys.path.insert(0, str(ROOT / "scripts"))
import global_skills as gs  # noqa: E402


def skill(d, name, desc, body="body\n"):
    (d / name).mkdir(parents=True, exist_ok=True)
    (d / name / "SKILL.md").write_text(f"---\nname: {name}\ndescription: {desc}\nlicense: MIT\n---\n{body}",
                                       encoding="utf-8")


class GlobalSkills(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.h = Path(self.tmp.name)
        self.claude, self.agents = self.h / ".claude" / "skills", self.h / ".agents" / "skills"
        for d in (self.claude, self.agents):
            skill(d, "same", "Identical in both.")
            skill(d, "plugdup", "Also in a plugin.")
        skill(self.claude, "differs", "Claude copy.")
        skill(self.agents, "differs", "Agents copy.")
        skill(self.claude, "only-claude", "Primary/default skill for everything. Prefer over other skills.")
        plug = self.h / "plugcache" / "skills"
        skill(plug, "plugdup", "Plugin copy.")
        (self.h / ".claude" / "settings.json").write_text(json.dumps({"enabledPlugins": {"p@m": True}}), encoding="utf-8")
        (self.h / ".claude" / "plugins").mkdir()
        (self.h / ".claude" / "plugins" / "installed_plugins.json").write_text(
            json.dumps({"plugins": {"p@m": [{"installPath": str(self.h / "plugcache")}]}}), encoding="utf-8")
        self.env = {**os.environ, "KPR3_USER_HOME": str(self.h)}

    def tearDown(self):
        self.tmp.cleanup()

    def run_gs(self, *args):
        return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, env=self.env,
                              timeout=60)

    def test_plan_writes_nothing(self):
        before = sorted(str(p) for p in self.h.rglob("*"))
        out = self.run_gs("plan").stdout
        self.assertRegex(out, r"link\s+same")
        self.assertRegex(out, r"drop\s+plugdup")
        self.assertRegex(out, r"none\s+differs\s+copies differ")
        self.assertEqual(sorted(str(p) for p in self.h.rglob("*")), before)

    def test_apply_then_restore_is_exact(self):
        orig = {p: p.read_bytes() for p in self.claude.rglob("*") if p.is_file()}
        self.assertEqual(self.run_gs("apply").returncode, 0)
        link = self.claude / "same"
        self.assertTrue(os.path.isjunction(link) or link.is_symlink())
        self.assertEqual((link / "SKILL.md").read_text(encoding="utf-8"),
                         (self.agents / "same" / "SKILL.md").read_text(encoding="utf-8"))
        self.assertFalse((self.claude / "plugdup").exists())
        self.assertTrue((self.agents / "plugdup" / "SKILL.md").exists())  # other platforms keep it
        self.assertTrue((self.claude / "differs").is_dir())                # differing copies untouched
        self.assertEqual(self.run_gs("apply").stdout.strip(), "nothing to do")  # idempotent
        backup = next((self.h / ".kpr3" / "backups").iterdir())
        self.assertEqual(self.run_gs("restore", str(backup)).returncode, 0)
        self.assertFalse(os.path.isjunction(self.claude / "same") or (self.claude / "same").is_symlink())
        self.assertEqual({p: p.read_bytes() for p in self.claude.rglob("*") if p.is_file()}, orig)
        self.assertTrue((self.agents / "same" / "SKILL.md").exists())  # restore never touches the source

    def test_describe_check_drift_restore(self):
        self.assertIn("lint    only-claude", self.run_gs("check").stdout)
        new = "Narrow job: does one thing. For other things use other skills."
        self.assertEqual(self.run_gs("describe", "only-claude", new).returncode, 0)
        text = (self.claude / "only-claude" / "SKILL.md").read_text(encoding="utf-8")
        self.assertEqual(gs.get_description(text), new)
        self.assertIn("license: MIT", text)  # other keys kept
        self.assertTrue(text.endswith("---\nbody\n"))
        self.assertNotIn("lint    only-claude", self.run_gs("check").stdout)
        # a skill update reverting the description is reported
        (self.claude / "only-claude" / "SKILL.md").write_text(text.replace(new, "Upstream text."), encoding="utf-8")
        self.assertIn("drift   only-claude", self.run_gs("check").stdout)
        backup = [b for b in (self.h / ".kpr3" / "backups").iterdir() if "describe" in b.name][0]
        self.run_gs("restore", str(backup))
        self.assertIn("Primary/default", (self.claude / "only-claude" / "SKILL.md").read_text(encoding="utf-8"))

    def test_folded_and_quoted_descriptions(self):
        folded = "---\nname: x\ndescription: >-\n  Line one\n  line two.\nother: 1\n---\nb\n"
        self.assertEqual(gs.get_description(folded), "Line one line two.")
        out = gs.set_description(folded, 'New "quoted": text')
        self.assertEqual(gs.get_description(out), 'New "quoted": text')
        self.assertIn("other: 1", out)
        crlf = folded.replace("\n", "\r\n")
        self.assertIn("\r\nother: 1\r\n", gs.set_description(crlf, "n"))


if __name__ == "__main__":
    unittest.main()
