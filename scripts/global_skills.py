"""Govern the user's global skill folders: one source of truth, no duplicates, no conflicting descriptions.

    python scripts/global_skills.py plan                          # what apply would do; writes nothing
    python scripts/global_skills.py apply                         # link identical mirrors, drop plugin-duplicated copies
    python scripts/global_skills.py describe <skill> "<text>"     # rewrite one description (backed up, recorded)
    python scripts/global_skills.py check                         # links intact, descriptions as recorded, lint
    python scripts/global_skills.py restore <backup folder>       # undo one apply or describe, exactly

Layout it produces is the `skills` CLI's own "symlink" mode ("single source of truth"): the real
folder stays in ~/.agents/skills (read by Codex, Gemini CLI and OpenCode) and ~/.claude/skills/<name>
becomes a link to it (a junction on Windows, as that CLI makes). A Claude copy whose skill an enabled
Claude Code plugin already provides is moved out of ~/.claude/skills (Claude then loads only the
plugin's copy); ~/.agents/skills keeps its copy for the other platforms.
Nothing is deleted: every replaced folder or file is moved to ~/.kpr3/backups/<time>/ with a
manifest that `restore` replays. Descriptions changed by `describe` are recorded in
~/.kpr3/overrides.json so `check` reports when a skill update reverts them.
KPR3_USER_HOME overrides the home folder (tests).
"""

import json
import os
import re
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from install import is_link, make_link, remove_path, tree_hash, user_home  # noqa: E402

SKIP = {".trash", "synced"}  # Claude's own folders, not skills
PRIORITY_CLAIM = re.compile(r"\b(primary|default)\b[^.]{0,40}\bskill\b|\bprefer(?:red)? (?:this )?over\b|"
                            r"\buse this even when\b|\balways use this\b|\bmay only supplement\b", re.I)


def paths():
    h = user_home()
    return {"home": h, "claude": h / ".claude" / "skills", "agents": h / ".agents" / "skills",
            "kpr3": h / ".kpr3", "overrides": h / ".kpr3" / "overrides.json",
            "settings": h / ".claude" / "settings.json",
            "plugins": h / ".claude" / "plugins" / "installed_plugins.json"}


def read_json(p, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


# --------------------------------------------------------------- frontmatter
FM = re.compile(r"\A(---\r?\n)(.*?)(\r?\n---)", re.S)


def get_description(text):
    m = FM.match(text)
    if not m:
        return None
    lines, out, on = m.group(2).splitlines(), [], False
    for line in lines:
        if re.match(r"^description\s*:", line):
            on = True
            out.append(line.split(":", 1)[1].strip())
        elif on and (line.startswith((" ", "\t")) or not line.strip()):
            out.append(line.strip())
        elif on:
            break
    if not out:
        return None
    v = " ".join(x for x in out if x not in (">-", ">", "|", "|-")).strip()
    if len(v) > 1 and v[0] == v[-1] and v[0] in "\"'":
        v = json.loads(v) if v[0] == '"' else v[1:-1]
    return v


def set_description(text, desc):
    m = FM.match(text)
    nl = "\r\n" if "\r\n" in m.group(0) else "\n"
    out, skipping = [], False
    for line in m.group(2).splitlines():
        if re.match(r"^description\s*:", line):
            out.append("description: " + json.dumps(desc, ensure_ascii=False))  # JSON string = YAML double-quoted
            skipping = True
        elif skipping and (line.startswith((" ", "\t")) or not line.strip()):
            continue
        else:
            skipping = False
            out.append(line)
    return m.group(1) + nl.join(out) + m.group(3) + text[m.end():]


# ------------------------------------------------------------------- facts
def plugin_skills(p):
    """{skill name: plugin} for skills shipped by enabled Claude Code plugins."""
    enabled = {k for k, v in read_json(p["settings"], {}).get("enabledPlugins", {}).items() if v}
    installed = read_json(p["plugins"], {})
    installed = installed.get("plugins", installed)
    out = {}
    for key, entries in installed.items():
        if key not in enabled:
            continue
        for e in entries if isinstance(entries, list) else [entries]:
            d = Path(e.get("installPath", "")) / "skills"
            if d.is_dir():
                for s in d.iterdir():
                    if (s / "SKILL.md").exists():
                        out[s.name] = key
    return out


def plan(p):
    rows = []
    provided = plugin_skills(p)
    if not (p["claude"].is_dir() and p["agents"].is_dir()):
        return rows
    for name in sorted(set(os.listdir(p["claude"])) & set(os.listdir(p["agents"])) - SKIP):
        c, a = p["claude"] / name, p["agents"] / name
        if not (a / "SKILL.md").exists():
            continue
        if is_link(c):
            state = "linked" if c.resolve() == a.resolve() else "link elsewhere (left alone)"
            rows.append({"name": name, "action": "none", "state": state})
        elif name in provided:
            rows.append({"name": name, "action": "drop", "state": f"also shipped by enabled plugin {provided[name]}"})
        elif tree_hash(c) == tree_hash(a):
            rows.append({"name": name, "action": "link", "state": "identical copy"})
        else:
            rows.append({"name": name, "action": "none", "state": "copies differ (left alone)"})
    return rows


# ----------------------------------------------------------------- actions
def new_backup(p, kind):
    b = p["kpr3"] / "backups" / (time.strftime("%Y%m%d-%H%M%S") + "-" + kind)
    b.mkdir(parents=True)
    return b


def write_manifest(b, actions):
    (b / "manifest.json").write_text(json.dumps(actions, indent=1), encoding="utf-8")


def apply(p):
    todo = [r for r in plan(p) if r["action"] in ("link", "drop")]
    if not todo:
        print("nothing to do")
        return 0
    b = new_backup(p, "apply")
    done = []
    for r in todo:
        c, a = p["claude"] / r["name"], p["agents"] / r["name"]
        before = tree_hash(c)
        saved = b / "claude-skills" / r["name"]
        saved.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(c), str(saved))
        step = {"action": r["action"], "name": r["name"], "path": str(c), "backup": str(saved)}
        if r["action"] == "link":
            try:
                make_link(a, c)
                if tree_hash(c) != before:
                    raise OSError("content through the link differs")
            except OSError as e:
                remove_path(c)
                shutil.move(str(saved), str(c))
                print(f"{r['name']}: link failed ({e}); copy restored")
                continue
        done.append(step)
        write_manifest(b, done)  # after every step, so an interrupted run is still restorable
        print(f"{r['action']:5} {r['name']}  ({r['state']})")
    print(f"backup: {b}")
    return 0


def describe(p, name, desc):
    f = None
    for root in (p["claude"], p["agents"]):
        if (root / name / "SKILL.md").exists():
            f = (root / name / "SKILL.md").resolve()
            break
    if not f:
        print(f"no skill {name}")
        return 1
    text = f.read_text(encoding="utf-8")
    old = get_description(text)
    b = new_backup(p, "describe-" + name)
    shutil.copy2(f, b / "SKILL.md")
    new = set_description(text, desc)
    if get_description(new) != desc:
        print("refused: could not rewrite the description cleanly")
        return 1
    f.write_text(new, encoding="utf-8", newline="")
    write_manifest(b, [{"action": "describe", "name": name, "path": str(f), "backup": str(b / "SKILL.md")}])
    ov = read_json(p["overrides"], {})
    ov[name] = {"description": desc, "previous": old, "file": str(f), "backup": str(b)}
    p["overrides"].parent.mkdir(parents=True, exist_ok=True)
    p["overrides"].write_text(json.dumps(ov, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"described {name}; backup: {b}")
    return 0


def restore(p, folder):
    b = Path(folder)
    steps = read_json(b / "manifest.json", None)
    if steps is None:
        print(f"no manifest in {b}")
        return 1
    ov = read_json(p["overrides"], {})
    for s in reversed(steps):
        target, saved = Path(s["path"]), Path(s["backup"])
        if s["action"] == "describe":
            shutil.copy2(saved, target)
            ov.pop(s["name"], None)
        else:
            if is_link(target):
                remove_path(target)
            if target.exists():
                print(f"{target} exists and is not a link; left alone")
                continue
            shutil.move(str(saved), str(target))
        print(f"restored {s['name']}")
    if p["overrides"].exists():
        p["overrides"].write_text(json.dumps(ov, indent=1, ensure_ascii=False), encoding="utf-8")
    return 0


def check(p):
    ok = True
    for r in plan(p):
        if r["action"] != "none" or r["state"] != "linked":
            print(f"mirror  {r['name']}: {r['state']}" + (f" -> run apply" if r["action"] != "none" else ""))
            ok &= r["action"] == "none"
    for name, o in read_json(p["overrides"], {}).items():
        f = Path(o["file"])
        cur = get_description(f.read_text(encoding="utf-8")) if f.exists() else None
        if cur != o["description"]:
            print(f"drift   {name}: description changed since `describe` (a skill update?). Re-run describe or accept it.")
            ok = False
    for root in (p["claude"], p["agents"]):
        for s in sorted(root.glob("*/SKILL.md")) if root.is_dir() else []:
            d = get_description(s.read_text(encoding="utf-8")) or ""
            m = PRIORITY_CLAIM.search(d)
            if m:
                print(f"lint    {s.parent.name}: description claims priority over other skills ('{m.group(0)}')")
                ok = False
    dup = set(plugin_skills(p)) & {d.name for d in p["claude"].iterdir()} - SKIP if p["claude"].is_dir() else set()
    for name in sorted(dup):
        print(f"dup     {name}: in ~/.claude/skills and an enabled plugin")
        ok = False
    print("CHECK " + ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


def main(argv):
    p = paths()
    cmd = argv[0] if argv else "plan"
    if cmd == "plan":
        for r in plan(p):
            print(f"{r['action']:5} {r['name']:32} {r['state']}")
        return 0
    if cmd == "apply":
        return apply(p)
    if cmd == "describe" and len(argv) == 3:
        return describe(p, argv[1], argv[2])
    if cmd == "restore" and len(argv) == 2:
        return restore(p, argv[1])
    if cmd == "check":
        return check(p)
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
