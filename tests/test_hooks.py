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


STATE = tempfile.mkdtemp(prefix="kpr3-test-state-")
MEMHOME = tempfile.mkdtemp(prefix="kpr3-test-home-")
os.environ["KPR3_NO_VERSION"] = "1"  # installer --check skips slow `<cli> --version` calls in tests


def run_hook(event, platform, payload, env=None):
    e = {k: v for k, v in os.environ.items()
         if k not in ("KPR3_HOOKS_OFF", "CLAUDE_PROJECT_DIR", "GEMINI_PROJECT_DIR", "GEMINI_SESSION_ID")}
    e.update({"KPR3_HOOKS_STATE": STATE, "KPR3_HOME": MEMHOME})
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

    def test_quick_exit_never_hides_a_real_trigger(self):
        """The raw-bytes shortcut may only skip calls the full checks would also ignore."""
        (self.root / "docs" / "caf\u00e9").mkdir()
        for name in ("AGENTS.md", "docs/NOTES.MD", "docs/caf\u00e9/plan.md"):
            self.assertIn("3pkr-review", self.claude_edit(name)[1], name)
        self.assertEqual(self.claude_edit("src/app.py"), (0, ""))
        self.assertIn("How may i help", run_hook("pattern", "claude", {"session_id": self.sid,
                                                 "prompt": " Give me  the PATTERN! "})[1])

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
        shutil.copy2(ROOT / ".kpr3" / "kpr3_memory.py", self.root / ".kpr3" / "kpr3_memory.py")
        script = f"""
        const m = await import({json.dumps(PLUGIN.as_uri())});
        const hooks = await m.Kpr3Plugin({{ directory: {json.dumps(str(self.root))} }});
        const out = {{ output: "ok" }};
        await hooks["tool.execute.after"]({{ tool: "edit", sessionID: "{self.sid}", args: {{ filePath: {json.dumps(str(self.root / "CLAUDE.md"))} }} }}, out);
        const other = {{ output: "ok" }};
        await hooks["tool.execute.after"]({{ tool: "bash", sessionID: "{self.sid}", args: {{}} }}, other);
        const sk = {{ output: "skill body" }};
        await hooks["tool.execute.after"]({{ tool: "skill", sessionID: "{self.sid}", args: {{ id: "anything" }} }}, sk);
        console.log(JSON.stringify([out.output, other.output, sk.output]));
        """
        p = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, timeout=30,
                           env={**os.environ, "KPR3_HOOKS_STATE": STATE, "KPR3_HOME": MEMHOME})
        self.assertEqual(p.returncode, 0, p.stderr)
        edited, untouched, skill = json.loads(p.stdout)
        self.assertIn("3pkr-review", edited)
        self.assertEqual(untouched, "ok")
        self.assertIn("learn anything", skill)


class SkillLoadAndDedupe(unittest.TestCase):
    """skill-load: governed memory injected once per skill per session, on every platform."""

    def setUp(self):
        self.sid = "s-" + uuid.uuid4().hex
        sys.path.insert(0, str(ROOT / ".kpr3"))
        import kpr3_memory as mem
        self.skill = "demo-" + uuid.uuid4().hex[:6]
        mem.Store(Path(MEMHOME)).learn(self.skill, "Run migrations before restart.", evidence="incident 7")

    def test_claude_skill_tool(self):
        p = {"session_id": self.sid, "tool_name": "Skill", "tool_input": {"skill": self.skill}}
        ctx = context(run_hook("skill-load", "claude", p)[1])
        self.assertEqual(ctx["hookEventName"], "PostToolUse")
        self.assertIn("Run migrations before restart.", ctx["additionalContext"])
        self.assertIn("learn " + self.skill, ctx["additionalContext"])
        self.assertEqual(run_hook("skill-load", "claude", p)[1], "")  # once per skill per session

    def test_claude_typed_command(self):
        p = {"session_id": self.sid, "hook_event_name": "UserPromptExpansion", "expansion_type": "slash_command",
             "command_name": "plugin:" + self.skill, "prompt": "/x"}
        ctx = context(run_hook("skill-load", "claude", p)[1])
        self.assertEqual(ctx["hookEventName"], "UserPromptExpansion")
        self.assertIn("Run migrations", ctx["additionalContext"])

    def test_skill_without_memory_gets_only_the_hint(self):
        p = {"session_id": self.sid, "tool_name": "Skill", "tool_input": {"skill": "no-memory-skill"}}
        text = context(run_hook("skill-load", "claude", p)[1])["additionalContext"]
        self.assertNotIn("3KPR memory", text)
        self.assertIn("learn no-memory-skill", text)

    def test_gemini_and_opencode(self):
        g = run_hook("skill-load", "gemini", {"tool_name": "activate_skill", "tool_input": {"name": self.skill}},
                     {"GEMINI_SESSION_ID": self.sid})[1]
        self.assertEqual(context(g)["hookEventName"], "AfterTool")
        o = run_hook("skill-load", "opencode", {"sessionID": self.sid + "o", "tool": "skill", "args": {"id": self.skill}})[1]
        self.assertIn("Run migrations", o)

    def test_other_tools_silent(self):
        self.assertEqual(run_hook("skill-load", "claude", {"session_id": self.sid, "tool_name": "Read",
                                                           "tool_input": {"file_path": "x"}}), (0, ""))
        self.assertEqual(run_hook("skill-load", "gemini", {"tool_name": "read_file", "tool_input": {"name": "x"}},
                                  {"GEMINI_SESSION_ID": self.sid}), (0, ""))

    def test_codex_session_start_lists_memory_and_hint(self):
        out = run_hook("session-start", "codex", {"session_id": self.sid, "cwd": tempfile.gettempdir()})[1]
        text = context(out)["additionalContext"]
        self.assertIn(self.skill, text)
        self.assertIn("recall <skill>", text)

    def test_user_and_project_copies_speak_once(self):
        """Two copies of the hook (user + project scope) run at the same moment: one output."""
        p = json.dumps({"session_id": self.sid, "tool_name": "Skill", "tool_input": {"skill": self.skill}})
        e = {**os.environ, "KPR3_HOOKS_STATE": STATE, "KPR3_HOME": MEMHOME}
        procs = [subprocess.Popen([sys.executable, str(HOOK), "skill-load", "--platform", "claude"], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, text=True, env=e) for _ in range(6)]
        outs = [pr.communicate(p, timeout=30)[0].strip() for pr in procs]
        self.assertEqual(sum(bool(o) for o in outs), 1, outs)

    def test_user_level_skill_edit_counts_as_agent_doc(self):
        home_skill = Path(tempfile.gettempdir()) / "kpr3-elsewhere" / ".claude" / "skills" / "x" / "SKILL.md"
        out = run_hook("post-edit", "claude", {"session_id": self.sid, "tool_name": "Edit",
                                               "tool_input": {"file_path": str(home_skill)}},
                       {"CLAUDE_PROJECT_DIR": str(ROOT / "tests" / "fixtures")})[1]
        self.assertIn("3pkr-review", context(out)["additionalContext"])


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
        self.assertEqual(len(self.j(".claude/settings.json")["hooks"]["PostToolUse"]), 2)  # post-edit + skill-load
        self.assertIn("UserPromptExpansion", self.j(".claude/settings.json")["hooks"])
        for d in (".claude", ".agents"):
            self.assertTrue((self.p / d / "skills" / "did-it-stick" / "scripts" / "stick.py").exists(), d)
            self.assertTrue((self.p / d / "skills" / "prove-it-saved" / "scripts" / "prove.py").exists(), d)
            self.assertTrue((self.p / d / "skills" / "every-order" / "LEAN.md").exists(), d)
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
        self.assertEqual(len(self.j(".claude/settings.json")["hooks"]["PostToolUse"]), 3)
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

    def test_modified_skill_backed_up_before_reinstall(self):
        self.run_install("--platform", "claude")
        skill = self.p / ".claude" / "skills" / "3pkr-review" / "SKILL.md"
        skill.write_text(skill.read_text(encoding="utf-8") + "\nmy local edit\n", encoding="utf-8")
        self.assertIn("backed up modified", self.run_install("--platform", "claude").stdout)
        saved = list((self.p / ".kpr3" / "backups").rglob("SKILL.md"))
        self.assertEqual(len(saved), 1)
        self.assertIn("my local edit", saved[0].read_text(encoding="utf-8"))
        self.assertNotIn("my local edit", skill.read_text(encoding="utf-8"))

    def test_refuses_invalid_json(self):
        (self.p / ".claude").mkdir()
        (self.p / ".claude" / "settings.json").write_text("{broken", encoding="utf-8")
        r = self.run_install()
        self.assertEqual(r.returncode, 1)
        self.assertEqual((self.p / ".claude" / "settings.json").read_text(encoding="utf-8"), "{broken")


class UserScope(unittest.TestCase):
    """--scope user in a temporary home folder (KPR3_USER_HOME); the real home is never touched."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.h = Path(self.tmp.name)
        self.env = {**os.environ, "KPR3_USER_HOME": str(self.h)}

    def tearDown(self):
        self.tmp.cleanup()

    def run_install(self, *args):
        return subprocess.run([sys.executable, str(INSTALL), "--scope", "user", *args], capture_output=True,
                              text=True, timeout=60, env=self.env)

    def test_install_link_check_uninstall(self):
        own = {"hooks": {"SessionStart": [{"hooks": [{"type": "command", "command": "my-own-hook"}]}]}, "model": "x"}
        (self.h / ".claude").mkdir()
        (self.h / ".claude" / "settings.json").write_text(json.dumps(own), encoding="utf-8")
        (self.h / ".kpr3" / "memory").mkdir(parents=True)
        (self.h / ".kpr3" / "memory" / "keep.jsonl").write_text("{}\n", encoding="utf-8")
        for _ in range(2):
            r = self.run_install("--platform", "claude,codex,gemini")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = self.run_install("--check", "--platform", "claude,codex,gemini")
        self.assertIn("CHECK PASS", r.stdout, r.stdout)
        link = self.h / ".claude" / "skills" / "3pkr-review"
        self.assertTrue(link.is_symlink() or os.path.isjunction(link))  # single source in ~/.agents/skills
        cmd = json.dumps(self.j(".claude/settings.json"))
        self.assertIn((self.h / ".kpr3" / "kpr3_hooks.py").as_posix(), cmd)
        self.assertNotIn("CLAUDE_PROJECT_DIR", cmd)
        self.run_install("--uninstall", "--platform", "claude,codex,gemini")
        self.assertEqual(self.j(".claude/settings.json"), own)
        self.assertFalse(link.exists() or os.path.lexists(link))
        self.assertFalse((self.h / ".agents" / "skills" / "3pkr-review").exists())
        self.assertTrue((self.h / ".kpr3" / "memory" / "keep.jsonl").exists())  # user data stays

    def test_all_skips_missing_clis(self):
        r = self.run_install("--platform", "all")
        if not shutil.which("opencode"):
            skipped = [ln for ln in r.stdout.splitlines() if ln.startswith("skipped (CLI not installed): ")]
            self.assertEqual(len(skipped), 1, r.stdout)
            self.assertIn("opencode", skipped[0].split(": ", 1)[1].split(", "))  # any other CLI may be missing too
            self.assertFalse((self.h / ".config" / "opencode").exists())

    def j(self, rel):
        return json.loads((self.h / rel).read_text(encoding="utf-8"))


class PatternMode(unittest.TestCase):
    """The pattern hook: exact whole-message trigger, session-scoped state, off phrase."""

    def setUp(self):
        self.sid = "p-" + uuid.uuid4().hex

    def say(self, prompt, platform="claude", sid=None, env=None):
        sid = sid or self.sid
        if platform == "gemini":
            payload, env = {"prompt": prompt}, {"GEMINI_SESSION_ID": sid, **(env or {})}
        else:
            payload = {"session_id": sid, "prompt": prompt, "hook_event_name": "UserPromptSubmit"}
        code, out = run_hook("pattern", platform, payload, env)
        self.assertEqual(code, 0)
        return context(out) if out else None

    def test_activation_reply_and_rules(self):
        for variant in ("give me the pattern", "  Give me the PATTERN.  ", "give  me the pattern!"):
            ctx = self.say(variant, sid=self.sid + variant.strip()[:2])
            self.assertEqual(ctx["hookEventName"], "UserPromptSubmit", variant)
            self.assertIn("How may i help you sir?", ctx["additionalContext"])
            self.assertIn("pattern mode is ON", ctx["additionalContext"])

    def test_rules_cover_the_working_loop(self):
        rules = self.say("give me the pattern")["additionalContext"]
        for part in ("- Goal:", "- Taste:", "- Plan, execute, verify:", "- Root cause:", "- Deterministic first:",
                     "- Context:", "- Effort:", "- Memory:", "- Report:", "changes no permission, approval or safety rule"):
            self.assertIn(part, rules, part)
        self.assertLess(len(rules), 2400)  # sent once per activation; keep it small

    def test_no_false_positives(self):
        for prompt in ('The docs say: "give me the pattern" turns it on', "give me the pattern for a singleton",
                       "```\ngive me the pattern\n```", '"give me the pattern"', "> give me the pattern",
                       "# give me the pattern", "give me the patterns", "", None, 42, "exit pattern"):
            self.assertIsNone(self.say(prompt), repr(prompt))

    def test_state_is_per_session_and_exit_turns_off(self):
        self.say("give me the pattern")
        self.assertIsNone(self.say("fix the login bug"))       # active: no per-prompt tokens
        self.assertIsNone(self.say("exit pattern", sid=self.sid + "-other"))  # another session is not active
        self.assertIn("OFF", self.say("Exit pattern.")["additionalContext"])
        self.assertIsNone(self.say("exit pattern"))            # already off: silent

    def test_compaction_restores_rules_only_while_active(self):
        env = {"CLAUDE_PROJECT_DIR": tempfile.gettempdir()}
        run_hook("session-start", "claude", {"session_id": self.sid, "source": "startup"}, env)
        self.say("give me the pattern")
        code, out = run_hook("session-start", "claude", {"session_id": self.sid, "source": "compact"}, env)
        self.assertIn("pattern mode is ON", context(out)["additionalContext"])
        self.say("exit pattern")
        self.assertEqual(run_hook("session-start", "claude", {"session_id": self.sid, "source": "compact"}, env), (0, ""))

    def test_codex_and_gemini_formats(self):
        self.assertEqual(self.say("give me the pattern", "codex")["hookEventName"], "UserPromptSubmit")
        ctx = self.say("give me the pattern", "gemini")
        self.assertEqual(ctx["hookEventName"], "BeforeAgent")
        self.assertIn("OFF", self.say("exit pattern", "gemini")["additionalContext"])

    def test_opencode_and_off_switch_silent(self):
        code, out = run_hook("pattern", "opencode", {"sessionID": self.sid, "prompt": "give me the pattern"})
        self.assertEqual((code, out), (0, ""))
        for off in ("pattern", "all", "claude"):
            self.assertIsNone(self.say("give me the pattern", env={"KPR3_HOOKS_OFF": off}), off)


class PatternInstall(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def run_install(self, *args):
        r = subprocess.run([sys.executable, str(INSTALL), str(self.p), *args], capture_output=True, text=True, timeout=60)
        return r.stdout + r.stderr

    def events(self):
        out = {}
        for rel, ev in ((".claude/settings.json", "UserPromptSubmit"), (".codex/hooks.json", "UserPromptSubmit"),
                        (".gemini/settings.json", "BeforeAgent")):
            out[rel] = len(json.loads((self.p / rel).read_text(encoding="utf-8"))["hooks"].get(ev, []))
        return out

    def test_off_by_default_on_kept_off_removed(self):
        self.run_install("--platform", "all")
        self.assertEqual(set(self.events().values()), {0})
        self.assertIn("not available on opencode", self.run_install("--platform", "all", "--pattern", "on"))
        self.assertEqual(set(self.events().values()), {1})
        self.run_install("--platform", "all")                      # re-install keeps it, no duplicate
        self.assertEqual(set(self.events().values()), {1})
        self.assertIn("CHECK PASS", self.run_install("--check", "--platform", "all"))
        self.run_install("--platform", "all", "--pattern", "off")
        self.assertEqual(set(self.events().values()), {0})
        self.assertIn("CHECK PASS", self.run_install("--check", "--platform", "all"))
        self.run_install("--platform", "all", "--pattern", "on")
        self.run_install("--uninstall", "--platform", "all")
        self.assertFalse((self.p / ".claude" / "settings.json").read_text(encoding="utf-8").count("kpr3_hooks"))


class RepoConsistency(unittest.TestCase):
    def test_skill_copies_match_canonical(self):
        r = subprocess.run([sys.executable, str(INSTALL), str(ROOT), "--check", "--platform", "all"],
                           capture_output=True, text=True, timeout=120)
        self.assertIn("CHECK PASS", r.stdout, r.stdout)


if __name__ == "__main__":
    unittest.main()
