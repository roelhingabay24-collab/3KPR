"""Tests for the 3KPR hook core, its platform adapters, and scripts/install.py.

    python -m unittest tests.test_hooks -v

Platform payloads here are MOCKED from each platform's documented hook schema;
they prove the adapters parse and format correctly, not that a live CLI fires them.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOOK = ROOT / ".kpr3" / "kpr3_hooks.py"
INSTALL = ROOT / "scripts" / "install.py"
PLUGIN = ROOT / ".opencode" / "plugins" / "kpr3.js"


def run_hook(event, platform, payload, env=None):
    e = {k: v for k, v in os.environ.items()
         if k not in ("KPR3_HOOKS_OFF", "CLAUDE_PROJECT_DIR", "GEMINI_PROJECT_DIR", "GEMINI_SESSION_ID")}
    e.update(env or {})
    raw = payload if isinstance(payload, str) else json.dumps(payload)
    args = [sys.executable, str(HOOK), event] + (["--platform", platform] if platform else [])
    p = subprocess.run(args, input=raw, capture_output=True, text=True, env=e, timeout=20)
    return p.returncode, p.stdout.strip()


def context(out):
    return json.loads(out)["hookSpecificOutput"]


class CoreAndAdapters(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "docs").mkdir()
        self.sid = "t-" + uuid.uuid4().hex

    def tearDown(self):
        self.tmp.cleanup()

    def claude_edit(self, rel, sid=None):
        return run_hook("post-edit", "claude", {"session_id": sid or self.sid, "tool_name": "Edit",
                        "tool_input": {"file_path": str(self.root / rel)}}, {"CLAUDE_PROJECT_DIR": str(self.root)})

    # core behaviour, through the claude adapter
    def test_session_start_counts_pending(self):
        (self.root / "docs" / "DECISIONS.md").write_text("## Pending\n\n- a\n- b\n\n## Rejected\n\n- c\n", encoding="utf-8")
        code, out = run_hook("session-start", "claude", {"source": "startup"}, {"CLAUDE_PROJECT_DIR": str(self.root)})
        self.assertEqual(code, 0)
        self.assertEqual(context(out)["hookEventName"], "SessionStart")
        self.assertIn("2 pending", context(out)["additionalContext"])

    def test_session_start_silent_without_pending(self):
        env = {"CLAUDE_PROJECT_DIR": str(self.root)}
        self.assertEqual(run_hook("session-start", "claude", {}, env), (0, ""))
        (self.root / "docs" / "DECISIONS.md").write_text("## Pending\n\n## Rejected\n- x\n", encoding="utf-8")
        self.assertEqual(run_hook("session-start", "claude", {}, env), (0, ""))

    def test_agent_docs_trigger(self):
        for rel in ("CLAUDE.md", "AGENTS.md", "GEMINI.md", ".claude/skills/x/SKILL.md",
                    ".agents/skills/x/SKILL.md", "docs/GUIDE.md", "sub/CLAUDE.md"):
            code, out = self.claude_edit(rel)
            self.assertEqual(code, 0)
            self.assertIn("3pkr-review", context(out)["additionalContext"], rel)

    def test_non_docs_and_review_outputs_silent(self):
        for rel in ("src/app.py", "notes.md", "docs/DECISIONS.md", "CHANGELOG.md",
                    "docs/baselines/2026-12-20-CLAUDE.md", "tests/fixtures/sample-memory.md"):
            self.assertEqual(self.claude_edit(rel), (0, ""), rel)

    def test_once_per_doc_per_session(self):
        self.assertNotEqual(self.claude_edit("CLAUDE.md")[1], "")
        self.assertEqual(self.claude_edit("CLAUDE.md")[1], "")
        self.assertNotEqual(self.claude_edit("CLAUDE.md", sid=self.sid + "-b")[1], "")

    def test_off_switch_by_hook_and_platform(self):
        p = {"session_id": self.sid, "tool_input": {"file_path": str(self.root / "CLAUDE.md")}}
        for off in ("post-edit", "all", "claude"):
            self.assertEqual(run_hook("post-edit", "claude", p, {"KPR3_HOOKS_OFF": off}), (0, ""), off)

    def test_bad_input_never_fails(self):
        for platform in ("claude", "codex", "gemini", "opencode", "nope"):
            self.assertEqual(run_hook("post-edit", platform, "not json{"), (0, ""), platform)
            self.assertEqual(run_hook("post-edit", platform, {}), (0, ""), platform)
        self.assertEqual(run_hook("unknown-event", "claude", {}), (0, ""))

    # adapters (MOCKED payloads)
    def test_codex_apply_patch(self):
        patch = ("*** Begin Patch\n*** Update File: AGENTS.md\n@@\n-a\n+b\n*** Add File: src/x.py\n+print(1)\n"
                 "*** Update File: old.md\n*** Move to: docs/NEW.md\n*** End Patch\n")
        code, out = run_hook("post-edit", "codex", {"session_id": self.sid, "cwd": str(self.root), "turn_id": "1",
                             "tool_name": "apply_patch", "tool_input": {"command": patch}})
        ctx = context(out)
        self.assertEqual(ctx["hookEventName"], "PostToolUse")
        self.assertIn("AGENTS.md", ctx["additionalContext"])
        self.assertIn("NEW.md", ctx["additionalContext"])
        self.assertNotIn("x.py", ctx["additionalContext"])

    def test_codex_session_start(self):
        (self.root / "docs" / "DECISIONS.md").write_text("## Pending\n- a\n", encoding="utf-8")
        code, out = run_hook("session-start", "codex", {"cwd": str(self.root), "source": "startup"})
        self.assertIn("1 pending", context(out)["additionalContext"])

    def test_gemini_after_tool(self):
        code, out = run_hook("post-edit", "gemini", {"tool_name": "write_file",
                             "tool_input": {"file_path": str(self.root / "GEMINI.md"), "content": "x"}},
                             {"GEMINI_PROJECT_DIR": str(self.root), "GEMINI_SESSION_ID": self.sid})
        self.assertEqual(context(out)["hookEventName"], "AfterTool")
        # stdout must be exactly one JSON object for Gemini
        self.assertEqual(out.count("\n"), 0)

    def test_gemini_detected_without_flag(self):
        code, out = run_hook("post-edit", None, {"tool_input": {"file_path": str(self.root / "AGENTS.md")}},
                             {"GEMINI_PROJECT_DIR": str(self.root), "GEMINI_SESSION_ID": self.sid})
        self.assertEqual(context(out)["hookEventName"], "AfterTool")

    def test_opencode_plain_text(self):
        code, out = run_hook("post-edit", "opencode", {"directory": str(self.root), "sessionID": self.sid,
                             "tool": "edit", "args": {"filePath": str(self.root / "AGENTS.md")}})
        self.assertTrue(out.startswith("3KPR: AGENTS.md"))

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_opencode_plugin_under_node(self):
        (self.root / ".kpr3").mkdir()
        shutil.copy2(HOOK, self.root / ".kpr3" / HOOK.name)
        script = f"""
        const m = await import({json.dumps(PLUGIN.as_uri())});
        const hooks = await m.Kpr3Plugin({{ directory: {json.dumps(str(self.root))} }});
        const out = {{ output: "ok" }};
        await hooks["tool.execute.after"]({{ tool: "edit", sessionID: "{self.sid}", args: {{ filePath: {json.dumps(str(self.root / "CLAUDE.md"))} }} }}, out);
        const other = {{ output: "ok" }};
        await hooks["tool.execute.after"]({{ tool: "bash", sessionID: "{self.sid}", args: {{}} }}, other);
        console.log(JSON.stringify([out.output, other.output]));
        """
        p = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, timeout=30)
        self.assertEqual(p.returncode, 0, p.stderr)
        edited, untouched = json.loads(p.stdout)
        self.assertIn("3pkr-review", edited)
        self.assertEqual(untouched, "ok")


class Installer(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def run_install(self, *args):
        return subprocess.run([sys.executable, str(INSTALL), str(self.p), *args], capture_output=True, text=True, timeout=60)

    def j(self, rel):
        return json.loads((self.p / rel).read_text(encoding="utf-8"))

    def test_all_platforms_idempotent_and_check(self):
        for _ in range(2):
            self.assertEqual(self.run_install("--platform", "all").returncode, 0)
        r = self.run_install("--check", "--platform", "all")
        self.assertIn("CHECK PASS", r.stdout, r.stdout)
        self.assertEqual(len(self.j(".codex/hooks.json")["hooks"]["PostToolUse"]), 1)
        self.assertEqual(self.j(".gemini/settings.json")["hooks"]["AfterTool"][0]["hooks"][0]["timeout"], 10000)
        # opencode reuses an existing skill dir: no third copy
        self.assertFalse((self.p / ".opencode" / "skills").exists())

    def test_preserves_existing_config_and_uninstall_restores(self):
        originals = {
            ".claude/settings.json": {"permissions": {"allow": ["Bash(ls)"]},
                                      "hooks": {"PostToolUse": [{"matcher": "Write", "hooks": [{"type": "command", "command": "fmt"}]}]}},
            ".gemini/settings.json": {"context": {"fileName": ["AGENTS.md"]},
                                      "hooks": {"AfterTool": [{"matcher": "x", "hooks": [{"type": "command", "command": "lint"}]}]}},
            ".codex/hooks.json": {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "notify"}]}]}},
        }
        for rel, data in originals.items():
            (self.p / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.p / rel).write_text(json.dumps(data), encoding="utf-8")
        self.run_install("--platform", "all")
        self.assertEqual(self.j(".claude/settings.json")["permissions"], originals[".claude/settings.json"]["permissions"])
        self.assertEqual(len(self.j(".claude/settings.json")["hooks"]["PostToolUse"]), 2)
        self.assertEqual(self.run_install("--uninstall", "--platform", "all").returncode, 0)
        for rel, data in originals.items():
            self.assertEqual(self.j(rel), data, rel)
        self.assertFalse((self.p / ".kpr3").exists())
        self.assertFalse((self.p / ".agents" / "skills" / "3pkr-review").exists())

    def test_partial_uninstall_keeps_shared_skill(self):
        self.run_install("--platform", "codex,gemini")
        self.run_install("--uninstall", "--platform", "codex")
        self.assertTrue((self.p / ".agents" / "skills" / "3pkr-review" / "SKILL.md").exists())
        self.assertIn("CHECK PASS", self.run_install("--check", "--platform", "gemini").stdout)

    def test_modified_skill_copy_is_kept_and_flagged(self):
        self.run_install("--platform", "claude")
        skill = self.p / ".claude" / "skills" / "3pkr-review" / "SKILL.md"
        skill.write_text(skill.read_text(encoding="utf-8") + "\nlocal note\n", encoding="utf-8")
        self.assertIn("drifted", self.run_install("--check").stdout)
        self.run_install("--uninstall")
        self.assertTrue(skill.exists())

    def test_refuses_invalid_json(self):
        (self.p / ".claude").mkdir()
        (self.p / ".claude" / "settings.json").write_text("{broken", encoding="utf-8")
        r = self.run_install()
        self.assertEqual(r.returncode, 1)
        self.assertEqual((self.p / ".claude" / "settings.json").read_text(encoding="utf-8"), "{broken")


class RepoConsistency(unittest.TestCase):
    def test_skill_copies_match_canonical(self):
        r = subprocess.run([sys.executable, str(INSTALL), str(ROOT), "--check", "--platform", "all"],
                           capture_output=True, text=True, timeout=120)
        self.assertIn("CHECK PASS", r.stdout, r.stdout)


if __name__ == "__main__":
    unittest.main()
