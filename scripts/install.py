"""Install, check, or remove 3KPR in a project, per AI platform.

    python scripts/install.py <project> [--platform claude,codex,gemini,opencode|all]
    python scripts/install.py <project> --check   [--platform ...]
    python scripts/install.py <project> --uninstall [--platform ...]

Default platform: claude. Project scope only; never touches user/global settings.
Installs the shared hook core (.kpr3/kpr3_hooks.py), each platform's hook config,
and the 3pkr-review skill where that platform discovers skills:
  claude   .claude/settings.json hooks          skill: .claude/skills/
  codex    .codex/hooks.json                    skill: .agents/skills/
  gemini   .gemini/settings.json hooks          skill: .agents/skills/ (shared with codex)
  opencode .opencode/plugins/kpr3.js            skill: reuses .claude/ or .agents/skills/, else .opencode/skills/
Re-running never duplicates (3KPR entries are found by "kpr3_hooks.py" and replaced).
Settings files are backed up to <file>.kpr3.bak and written atomically; invalid
JSON is refused. Uninstall removes only 3KPR entries, and skill copies only if
unmodified.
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
CORE = REPO / ".kpr3" / "kpr3_hooks.py"
SKILL = REPO / ".claude" / "skills" / "3pkr-review"
PLUGIN = REPO / ".opencode" / "plugins" / "kpr3.js"
MARK = "kpr3_hooks.py"
ALL = ["claude", "codex", "gemini", "opencode"]
CLI = {"claude": "claude", "codex": "codex", "gemini": "gemini", "opencode": "opencode"}


# ------------------------------------------------------------------ helpers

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


def is_ours(group):
    return any(MARK in " ".join([str(h.get("command", ""))] + [str(a) for a in h.get("args", [])])
               for h in group.get("hooks", []))


def strip_ours(settings):
    hooks = settings.get("hooks", {})
    for event in list(hooks):
        hooks[event] = [g for g in hooks[event] if not is_ours(g)]
        if not hooks[event]:
            del hooks[event]
    if "hooks" in settings and not hooks:
        del settings["hooks"]


def count_ours(settings):
    return {e: sum(is_ours(g) for g in groups) for e, groups in settings.get("hooks", {}).items()
            if any(is_ours(g) for g in groups)}


def tree_hash(path):
    h = hashlib.sha256()
    for f in sorted(p for p in path.rglob("*") if p.is_file()):
        h.update(f.relative_to(path).as_posix().encode())
        h.update(f.read_bytes())
    return h.hexdigest()


def copy_tree(src, dst):
    if dst.resolve() == src.resolve():
        return
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__"))


# ------------------------------------------------------- per-platform config

def claude_groups(py):
    def g(arg, matcher):
        return {"matcher": matcher, "hooks": [{"type": "command", "command": py[0],
                "args": [*py[1:], "${CLAUDE_PROJECT_DIR}/.kpr3/" + MARK, arg, "--platform", "claude"], "timeout": 10}]}
    return {"SessionStart": g("session-start", "startup|resume|clear|compact"),
            "PostToolUse": g("post-edit", "Edit|Write|MultiEdit")}


def codex_groups(py):
    def g(arg, matcher):
        tail = f".kpr3/{MARK} {arg} --platform codex"
        return {"matcher": matcher, "hooks": [{"type": "command", "command": f"python3 {tail}",
                "commandWindows": f"python {tail}", "timeout": 10}]}
    return {"SessionStart": g("session-start", "startup|resume|clear|compact"),
            "PostToolUse": g("post-edit", "apply_patch|Edit|Write")}


def gemini_groups(py):
    def g(arg, matcher):
        return {"matcher": matcher, "hooks": [{"type": "command", "name": f"kpr3-{arg}",
                "command": f"{' '.join(py)} .kpr3/{MARK} {arg} --platform gemini", "timeout": 10000}]}
    return {"SessionStart": g("session-start", "startup|resume|clear"),
            "AfterTool": g("post-edit", "write_file|replace")}


HOOK_FILES = {
    "claude": (Path(".claude/settings.json"), claude_groups),
    "codex": (Path(".codex/hooks.json"), codex_groups),
    "gemini": (Path(".gemini/settings.json"), gemini_groups),
}


def skill_dir(platform, project, selected):
    if platform == "claude":
        return project / ".claude" / "skills" / SKILL.name
    if platform in ("codex", "gemini"):
        return project / ".agents" / "skills" / SKILL.name
    # opencode scans .opencode, .claude and .agents skills: reuse one to avoid a duplicate
    for d in (project / ".claude" / "skills" / SKILL.name, project / ".agents" / "skills" / SKILL.name):
        if d.exists() or ("claude" in selected and ".claude" in d.parts) or \
                ({"codex", "gemini"} & set(selected) and ".agents" in d.parts):
            return d
    return project / ".opencode" / "skills" / SKILL.name


# ------------------------------------------------------------------ actions

def install(project, platforms, py):
    (project / ".kpr3").mkdir(exist_ok=True)
    if (project / ".kpr3" / MARK).resolve() != CORE.resolve():
        shutil.copy2(CORE, project / ".kpr3" / MARK)
    for p in platforms:
        if p in HOOK_FILES:
            rel, groups = HOOK_FILES[p]
            settings = load_json(project / rel)
            strip_ours(settings)
            for event, group in groups(py).items():
                settings.setdefault("hooks", {}).setdefault(event, []).append(group)
            save_json(project / rel, settings)
        else:
            dst = project / ".opencode" / "plugins" / PLUGIN.name
            dst.parent.mkdir(parents=True, exist_ok=True)
            if dst.resolve() != PLUGIN.resolve():
                shutil.copy2(PLUGIN, dst)
        copy_tree(SKILL, skill_dir(p, project, platforms))
        print(f"installed {p}")


def uninstall(project, platforms):
    for p in platforms:
        if p in HOOK_FILES:
            rel, _ = HOOK_FILES[p]
            if (project / rel).exists():
                settings = load_json(project / rel)
                strip_ours(settings)
                save_json(project / rel, settings)
        else:
            dst = project / ".opencode" / "plugins" / PLUGIN.name
            if dst.exists() and dst.resolve() != PLUGIN.resolve():
                dst.unlink()
        d = skill_dir(p, project, platforms)
        others_need = any(skill_dir(o, project, ALL) == d and o not in platforms and installed(project, o) for o in ALL)
        if d.exists() and d.resolve() != SKILL.resolve() and not others_need and tree_hash(d) == tree_hash(SKILL):
            shutil.rmtree(d)
        print(f"removed {p}")
    if not any(installed(project, o) for o in ALL):
        core = project / ".kpr3" / MARK
        if core.exists() and core.resolve() != CORE.resolve():
            shutil.rmtree(project / ".kpr3")


def installed(project, p):
    if p in HOOK_FILES:
        f = project / HOOK_FILES[p][0]
        try:
            return f.exists() and bool(count_ours(load_json(f)))
        except json.JSONDecodeError:
            return False
    return (project / ".opencode" / "plugins" / PLUGIN.name).exists()


def check(project, platforms, py):
    ok = True
    print(f"python: {' '.join(py) if py else 'NOT FOUND'}")
    ok &= py is not None
    core = project / ".kpr3" / MARK
    same = core.exists() and filecmp.cmp(core, CORE, shallow=False)
    print(f"core:   {'ok' if same else 'MISSING or differs from ' + str(CORE)}")
    ok &= same
    for p in platforms:
        exe = shutil.which(CLI[p])
        ver = ""
        if exe:
            try:
                ver = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=30).stdout.strip().splitlines()[0]
            except (OSError, subprocess.TimeoutExpired, IndexError):
                ver = "version unknown"
        line = [f"{p:9} cli: {ver or 'not installed'}"]
        if p in HOOK_FILES:
            counts = count_ours(load_json(project / HOOK_FILES[p][0])) if (project / HOOK_FILES[p][0]).exists() else {}
            good = len(counts) == 2 and all(v == 1 for v in counts.values())
            line.append(f"hooks: {counts or 'none'}{'' if good else '  <- expected 2 events, 1 each'}")
            ok &= good
        else:
            present = (project / ".opencode" / "plugins" / PLUGIN.name).exists()
            line.append(f"plugin: {'ok' if present else 'MISSING'}")
            ok &= present
        d = skill_dir(p, project, platforms)
        sk = d.exists() and tree_hash(d) == tree_hash(SKILL)
        line.append(f"skill: {'ok' if sk else 'MISSING or drifted'} ({d.relative_to(project).as_posix()})")
        ok &= sk
        print("  ".join(line))
    print("CHECK " + ("PASS" if ok else "FAIL"))
    return ok


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("project", type=Path)
    ap.add_argument("--platform", default="claude")
    ap.add_argument("--uninstall", action="store_true")
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    project = a.project.resolve()
    platforms = ALL if a.platform == "all" else [p.strip() for p in a.platform.split(",") if p.strip()]
    bad = [p for p in platforms if p not in ALL]
    if bad or not project.is_dir():
        print(f"unknown platform {bad}" if bad else f"not a directory: {project}")
        return 2
    py = python_command()
    try:
        if a.check:
            return 0 if check(project, platforms, py) else 1
        if a.uninstall:
            uninstall(project, platforms)
            return 0
        if not py:
            print("no working Python 3 interpreter found (tried python, py -3, python3)")
            return 1
        install(project, platforms, py)
        return 0
    except json.JSONDecodeError as e:
        print(f"refusing to edit invalid JSON: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
