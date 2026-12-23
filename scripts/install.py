"""Install, check, or remove 3KPR per AI platform, for one project or for every project (user scope).

    python scripts/install.py <project> [--platform claude,codex,gemini,opencode|all]
    python scripts/install.py <project> --check     [--platform ...]
    python scripts/install.py <project> --uninstall [--platform ...]
    python scripts/install.py --scope user [--platform ...] [--check | --uninstall]
    add --pattern on|off to install: turns the optional pattern-mode prompt hook on or off

Default platform: claude. Installs the shared core (.kpr3/kpr3_hooks.py, kpr3_memory.py), each
platform's hook config, and the skills (3pkr-review, did-it-stick, prove-it-saved, every-order) where that platform discovers skills.

Project scope (<project>):
  claude   .claude/settings.json hooks          skill: .claude/skills/
  codex    .codex/hooks.json                    skill: .agents/skills/
  gemini   .gemini/settings.json hooks          skill: .agents/skills/ (shared with codex)
  opencode .opencode/plugins/kpr3.js            skill: reuses .claude/ or .agents/skills/, else .opencode/skills/
User scope (--scope user; applies to every project, existing and future):
  core     ~/.kpr3/                             (memory in ~/.kpr3/memory is never removed)
  claude   ~/.claude/settings.json hooks        skill: link ~/.claude/skills/<skill> -> ~/.agents/skills/
  codex    ~/.codex/hooks.json                  skill: ~/.agents/skills/ (single source of truth)
  gemini   ~/.gemini/settings.json hooks        skill: ~/.agents/skills/
  opencode ~/.config/opencode/plugins/kpr3.js   skill: ~/.agents/skills/
  With --platform all, platforms whose CLI is not installed are skipped.
Re-running never duplicates (3KPR entries are found by "kpr3_hooks.py" and replaced).
Settings files are backed up to <file>.kpr3.bak and written atomically; invalid JSON is
refused. Uninstall removes only 3KPR entries, and skill copies only if unmodified.
Pattern mode (claude, codex, gemini; off by default) adds a prompt hook that runs on every user
message (one Python start-up each). Without --pattern, a re-install keeps the current setting.
KPR3_USER_HOME overrides the home folder (tests).
"""

import argparse
import filecmp
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
CORE_DIR = REPO / ".kpr3"
CORE_FILES = ["kpr3_hooks.py", "kpr3_memory.py"]
SKILLS = [REPO / ".claude" / "skills" / n for n in ("3pkr-review", "did-it-stick", "prove-it-saved", "every-order")]
PLUGIN = REPO / ".opencode" / "plugins" / "kpr3.js"
MARK = "kpr3_hooks.py"
ALL = ["claude", "codex", "gemini", "opencode"]
CLI = {"claude": "claude", "codex": "codex", "gemini": "gemini", "opencode": "opencode"}


# ------------------------------------------------------------------ helpers

def user_home():
    return Path(os.environ.get("KPR3_USER_HOME") or Path.home())


def python_command():
    """First interpreter name that really runs Python 3 here (skips the Windows Store stub)."""
    for cand in (["python", "py -3", "python3"] if os.name == "nt" else ["python3", "python"]):
        parts = cand.split()
        if not shutil.which(parts[0]):
            continue
        try:
            out = subprocess.run([*parts, "-c", "import sys;print(sys.version_info[0])"],
                                 capture_output=True, text=True, timeout=10).stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            continue
        if out == "3":
            return parts
    return None


def load_json(path):
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))  # JSONDecodeError -> caller refuses


def save_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        shutil.copy2(path, path.with_name(path.name + ".kpr3.bak"))
    tmp = path.with_name(path.name + ".kpr3.tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def hook_text(h):
    return " ".join([str(h.get("command", "")), str(h.get("commandWindows", ""))] + [str(a) for a in h.get("args", [])])


def is_ours(group):
    return any(MARK in hook_text(h) for h in group.get("hooks", []))


def our_event(group):
    """Which 3KPR event a group runs (session-start, post-edit, skill-load, pattern)."""
    for h in group.get("hooks", []):
        words = hook_text(h).replace('"', " ").split()
        for ev in ("session-start", "post-edit", "skill-load", "pattern"):
            if MARK in hook_text(h) and ev in words:
                return ev
    return None


def strip_ours(settings):
    hooks = settings.get("hooks", {})
    for event in list(hooks):
        hooks[event] = [g for g in hooks[event] if not is_ours(g)]
        if not hooks[event]:
            del hooks[event]
    if "hooks" in settings and not hooks:
        del settings["hooks"]


def count_ours(settings):
    """{(native event, 3KPR event): count} for every 3KPR group in a settings file."""
    out = {}
    for e, groups in settings.get("hooks", {}).items():
        for g in groups:
            if is_ours(g):
                k = f"{e}:{our_event(g)}"
                out[k] = out.get(k, 0) + 1
    return out


def tree_hash(path):
    h = hashlib.sha256()
    for f in sorted(p for p in path.rglob("*") if p.is_file() and "__pycache__" not in p.parts):
        h.update(f.relative_to(path).as_posix().encode())
        h.update(f.read_bytes().replace(b"\r\n", b"\n"))
    return h.hexdigest()


def is_link(p):
    return p.is_symlink() or (hasattr(os.path, "isjunction") and os.path.isjunction(p))


def remove_path(p):
    if is_link(p):
        os.rmdir(p) if os.name == "nt" and not p.is_symlink() else p.unlink()  # never follows the link
    elif p.exists():
        shutil.rmtree(p)


def make_link(target, link):
    """Directory link like the `skills` CLI makes: a junction on Windows, a symlink elsewhere."""
    link.parent.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    else:
        os.symlink(target, link, target_is_directory=True)


def copy_tree(src, dst, backup_root=None):
    """Replace dst with a copy of src. A real folder that differs from src is first saved under
    backup_root (never next to dst, where a platform would discover it as a second skill)."""
    if dst.exists() and dst.resolve() == src.resolve():
        return
    if backup_root and dst.exists() and not is_link(dst) and tree_hash(dst) != tree_hash(src):
        import time
        keep = backup_root / (time.strftime("%Y%m%d-%H%M%S") + "-install") / dst.parent.parent.name / dst.name
        keep.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(dst, keep)
        print(f"backed up modified {dst} -> {keep}")
    remove_path(dst)
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__"))


# ------------------------------------------------------- per-platform config
# groups(cmd) -> [(native event, group)]; cmd(event) gives the hook's command fields.

def claude_groups(cmd, pattern=False):
    def g(ev, matcher):
        grp = {"hooks": [{"type": "command", **cmd(ev, "claude"), "timeout": 10}]}
        return {"matcher": matcher, **grp} if matcher is not None else grp
    return [("SessionStart", g("session-start", "startup|resume|clear|compact")),
            ("PostToolUse", g("post-edit", "Edit|Write|MultiEdit")),
            ("PostToolUse", g("skill-load", "Skill")),
            ("UserPromptExpansion", g("skill-load", None))] + ([("UserPromptSubmit", g("pattern", None))] if pattern else [])


def codex_groups(cmd, pattern=False):
    def g(ev, matcher):
        grp = {"hooks": [{"type": "command", **cmd(ev, "codex"), "timeout": 10}]}
        return {"matcher": matcher, **grp} if matcher is not None else grp
    # no skill-load: Codex reads SKILL.md through its shell tool; hooking every shell command
    # would add a Python start-up to each one. session-start lists the skills that have memory.
    return [("SessionStart", g("session-start", "startup|resume|clear|compact")),
            ("PostToolUse", g("post-edit", "apply_patch|Edit|Write"))] + ([("UserPromptSubmit", g("pattern", None))] if pattern else [])


def gemini_groups(cmd, pattern=False):
    def g(ev, matcher):
        grp = {"hooks": [{"type": "command", "name": f"kpr3-{ev}", **cmd(ev, "gemini"), "timeout": 10000}]}
        return {"matcher": matcher, **grp} if matcher is not None else grp
    return [("SessionStart", g("session-start", "startup|resume|clear")),
            ("AfterTool", g("post-edit", "write_file|replace")),
            ("AfterTool", g("skill-load", "activate_skill"))] + ([("BeforeAgent", g("pattern", None))] if pattern else [])


GROUPS = {"claude": claude_groups, "codex": codex_groups, "gemini": gemini_groups}


class Target:
    """Where one scope puts things."""

    def __init__(self, scope, project=None):
        self.scope = scope
        self.base = project if scope == "project" else user_home()

    @property
    def core(self):
        return self.base / ".kpr3"

    def hook_file(self, p):
        return self.base / {"claude": ".claude/settings.json", "codex": ".codex/hooks.json",
                            "gemini": ".gemini/settings.json"}[p]

    def plugin(self):
        rel = ".opencode/plugins" if self.scope == "project" else ".config/opencode/plugins"
        return self.base / rel / PLUGIN.name

    def skill_dirs(self, p, selected, skill):
        """(real copy, optional link to it) of one skill for platform p."""
        agents = self.base / ".agents" / "skills" / skill.name
        claude = self.base / ".claude" / "skills" / skill.name
        if self.scope == "user":
            return (agents, claude) if p == "claude" else (agents, None)
        if p == "claude":
            return claude, None
        if p in ("codex", "gemini"):
            return agents, None
        # opencode scans .opencode, .claude and .agents skills: reuse one to avoid a duplicate
        for d in (claude, agents):
            if d.exists() or ("claude" in selected and d == claude) or ({"codex", "gemini"} & set(selected) and d == agents):
                return d, None
        return self.base / ".opencode" / "skills" / skill.name, None

    def command(self, py):
        # -S skips site-packages, which the hooks never use: about half of Python's start-up on Windows.
        # Claude Code only: Codex asks the user to trust a hook again whenever its command changes.
        def cmd(ev, platform):
            if self.scope == "project":
                if platform == "claude":
                    return {"command": py[0], "args": [*py[1:], "-S", "${CLAUDE_PROJECT_DIR}/.kpr3/" + MARK, ev,
                                                       "--platform", "claude"]}
                tail = f".kpr3/{MARK} {ev} --platform {platform}"
            else:
                script = (self.core / MARK).as_posix()
                if platform == "claude":
                    return {"command": py[0], "args": [*py[1:], "-S", script, ev, "--platform", "claude"]}
                tail = f'"{script}" {ev} --platform {platform}'
            if platform == "codex":
                return {"command": f"python3 {tail}", "commandWindows": f"python {tail}"}
            return {"command": f"{' '.join(py)} {tail}"}
        return cmd


def pattern_on(settings):
    return any(k.endswith(":pattern") for k in count_ours(settings))


# ------------------------------------------------------------------ actions

def install(t, platforms, py, pattern=None):
    """pattern: True / False turns the pattern-mode prompt hook on / off; None keeps each file's setting."""
    t.core.mkdir(parents=True, exist_ok=True)
    for f in CORE_FILES:
        if (t.core / f).resolve() != (CORE_DIR / f).resolve():
            shutil.copy2(CORE_DIR / f, t.core / f)
    for p in platforms:
        if p in GROUPS:
            path = t.hook_file(p)
            settings = load_json(path)
            on = pattern_on(settings) if pattern is None else pattern
            strip_ours(settings)
            for event, group in GROUPS[p](t.command(py), on):
                settings.setdefault("hooks", {}).setdefault(event, []).append(group)
            save_json(path, settings)
        else:
            dst = t.plugin()
            dst.parent.mkdir(parents=True, exist_ok=True)
            if dst.resolve() != PLUGIN.resolve():
                shutil.copy2(PLUGIN, dst)
            if pattern:
                print("pattern mode: not available on opencode (no documented prompt-context hook)")
        for skill in SKILLS:
            real, link = t.skill_dirs(p, platforms, skill)
            copy_tree(skill, real, t.core / "backups")
            if link is not None and not (link.exists() and link.resolve() == real.resolve()):
                if link.exists() and not is_link(link) and tree_hash(link) != tree_hash(skill):
                    print(f"kept modified {link}; not linked")
                else:
                    remove_path(link)
                    try:
                        make_link(real, link)
                    except OSError:
                        copy_tree(real, link, t.core / "backups")  # no link support: fall back to a copy (--check flags drift)
        print(f"installed {p} ({t.scope})" + (f", pattern mode {'on' if on else 'off'}" if p in GROUPS else ""))


def installed(t, p):
    if p in GROUPS:
        f = t.hook_file(p)
        try:
            return f.exists() and bool(count_ours(load_json(f)))
        except json.JSONDecodeError:
            return False
    return t.plugin().exists()


def uninstall(t, platforms):
    for p in platforms:
        if p in GROUPS:
            if t.hook_file(p).exists():
                settings = load_json(t.hook_file(p))
                strip_ours(settings)
                save_json(t.hook_file(p), settings)
        else:
            dst = t.plugin()
            if dst.exists() and dst.resolve() != PLUGIN.resolve():
                dst.unlink()
        for skill in SKILLS:
            real, link = t.skill_dirs(p, platforms, skill)
            if link is not None and is_link(link):
                remove_path(link)
            others_need = any(t.skill_dirs(o, ALL, skill)[0] == real and o not in platforms and installed(t, o) for o in ALL)
            if real.exists() and real.resolve() != skill.resolve() and not others_need and tree_hash(real) == tree_hash(skill):
                remove_path(real)
        print(f"removed {p} ({t.scope})")
    if not any(installed(t, o) for o in ALL):
        for f in CORE_FILES:
            c = t.core / f
            if c.exists() and c.resolve() != (CORE_DIR / f).resolve():
                c.unlink()
        if t.core.exists() and not any(t.core.iterdir()):
            t.core.rmdir()  # memory/ and backups/ are user data: a non-empty folder stays


def expected(p, pattern=False):
    return {f"{e}:{our_event(g)}" for e, g in GROUPS[p](lambda ev, pl: {"command": f"x {MARK} {ev}"}, pattern)}


def check(t, platforms, py):
    ok = True
    print(f"scope:  {t.scope} ({t.base})")
    print(f"python: {' '.join(py) if py else 'NOT FOUND'}")
    ok &= py is not None
    for f in CORE_FILES:
        same = (t.core / f).exists() and filecmp.cmp(t.core / f, CORE_DIR / f, shallow=False)
        print(f"core:   {f} {'ok' if same else 'MISSING or differs from ' + str(CORE_DIR / f)}")
        ok &= same
    for p in platforms:
        exe = None if os.environ.get("KPR3_NO_VERSION") else shutil.which(CLI[p])
        ver = "" if exe or not os.environ.get("KPR3_NO_VERSION") else "not queried"
        if exe:
            try:
                ver = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=30).stdout.strip().splitlines()[0]
            except (OSError, subprocess.TimeoutExpired, IndexError):
                ver = "version unknown"
        line = [f"{p:9} cli: {ver or 'not installed'}"]
        if p in GROUPS:
            counts = count_ours(load_json(t.hook_file(p))) if t.hook_file(p).exists() else {}
            want = expected(p, any(k.endswith(":pattern") for k in counts))
            good = set(counts) == want and all(v == 1 for v in counts.values())
            line.append(f"hooks: {counts or 'none'}{'' if good else '  <- expected ' + str(sorted(want)) + ', 1 each'}")
            ok &= good
        else:
            present = t.plugin().exists()
            line.append(f"plugin: {'ok' if present else 'MISSING'}")
            ok &= present
        for skill in SKILLS:
            for d in t.skill_dirs(p, platforms, skill):
                if d is None:
                    continue
                sk = d.exists() and tree_hash(d) == tree_hash(skill)
                line.append(f"skill: {'ok' if sk else 'MISSING or drifted'} ({d.relative_to(t.base).as_posix()}"
                            f"{' -> link' if is_link(d) else ''})")
                ok &= sk
        print("  ".join(line))
    print("CHECK " + ("PASS" if ok else "FAIL"))
    return ok


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("project", type=Path, nargs="?")
    ap.add_argument("--scope", choices=["project", "user"], default="project")
    ap.add_argument("--platform", default="claude")
    ap.add_argument("--uninstall", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--pattern", choices=["on", "off"], help="pattern-mode prompt hook (default: keep current)")
    a = ap.parse_args()
    if a.scope == "project" and not a.project:
        ap.error("give a project folder, or --scope user")
    platforms = ALL if a.platform == "all" else [p.strip() for p in a.platform.split(",") if p.strip()]
    bad = [p for p in platforms if p not in ALL]
    project = a.project.resolve() if a.project else None
    if bad or (project and not project.is_dir()):
        print(f"unknown platform {bad}" if bad else f"not a directory: {project}")
        return 2
    t = Target(a.scope, project)
    if a.scope == "user" and a.platform == "all":
        missing = [p for p in platforms if not shutil.which(CLI[p])]
        if missing:
            print(f"skipped (CLI not installed): {', '.join(missing)}")
        platforms = [p for p in platforms if p not in missing]
    py = python_command()
    try:
        if a.check:
            return 0 if check(t, platforms, py) else 1
        if a.uninstall:
            uninstall(t, platforms)
            return 0
        if not py:
            print("no working Python 3 interpreter found (tried python, py -3, python3)")
            return 1
        install(t, platforms, py, None if a.pattern is None else a.pattern == "on")
        return 0
    except json.JSONDecodeError as e:
        print(f"refusing to edit invalid JSON: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
