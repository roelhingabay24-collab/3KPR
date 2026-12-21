"""Audit installed Agent Skills: per-session token cost, duplicates, and overlaps.

    python scripts/skill_audit.py [--root DIR ...] [--json] [--threshold 0.30]

Default roots: the project's .claude/skills and .agents/skills, the user's
~/.claude/skills and ~/.agents/skills, and plugin skills under
~/.claude/plugins. Read-only: never edits or deletes anything.

Token figures are estimates (characters / 4) of what each skill adds to every
session: the name + description of model-invocable skills. Skills with
`disable-model-invocation: true` are listed but cost ~0 until invoked.
Overlap is word-set (Jaccard) similarity of descriptions: a prompt to look,
not proof of duplication.
"""

import argparse
import os
import json
import re
from itertools import combinations
from pathlib import Path

STOP = set("a an the and or of to for in on with when use this that is are be it as by from your you any not do".split())


def frontmatter(text):
    m = re.match(r"^---\s*\n(.*?)\n---", text, re.S)
    if not m:
        return {}
    out, key = {}, None
    for line in m.group(1).splitlines():
        kv = re.match(r"^([A-Za-z_-]+):\s*(.*)$", line)
        if kv:
            key, val = kv.group(1), kv.group(2).strip()
            out[key] = val.strip("'\"") if val not in ("|", ">", ">-", "|-") else ""
        elif key and line.startswith((" ", "\t")):
            out[key] = (out[key] + " " + line.strip()).strip()
    return out


def default_roots(project):
    home = Path.home()
    roots = [project / ".claude" / "skills", project / ".agents" / "skills",
             home / ".claude" / "skills", home / ".agents" / "skills"]
    # Only plugins that are installed AND enabled; marketplaces hold many that never load.
    try:
        installed = json.loads((home / ".claude" / "plugins" / "installed_plugins.json").read_text(encoding="utf-8"))
        enabled = json.loads((home / ".claude" / "settings.json").read_text(encoding="utf-8")).get("enabledPlugins", {})
    except (OSError, json.JSONDecodeError):
        return roots
    for key, entries in installed.get("plugins", installed).items():
        if enabled.get(key) is not True:
            continue
        for e in entries if isinstance(entries, list) else [entries]:
            if e.get("installPath"):
                roots.append(Path(e["installPath"]) / "skills")
    return roots


def scan(roots):
    skills, seen = [], set()
    for root in roots:
        if not root.exists():
            continue
        for md in sorted(root.glob("*/SKILL.md")):
            real = os.path.realpath(md.parent)
            if real in seen:  # a link (e.g. ~/.claude/skills/x -> ~/.agents/skills/x): same files, count once
                continue
            seen.add(real)
            fm = frontmatter(md.read_text(encoding="utf-8", errors="replace"))
            desc = fm.get("description", "")
            auto = fm.get("disable-model-invocation", "").lower() != "true"
            skills.append({"name": fm.get("name") or md.parent.name, "path": str(md),
                           "model_invocable": auto, "desc_chars": len(desc),
                           "est_tokens": (len(fm.get("name", "")) + len(desc)) // 4 if auto else 0,
                           "words": sorted(w for w in re.findall(r"[a-z][a-z-]+", desc.lower()) if w not in STOP)})
    return skills


def report(skills, threshold):
    names = {}
    for s in skills:
        names.setdefault(s["name"], []).append(s["path"])
    dups = {n: p for n, p in names.items() if len(p) > 1}
    overlaps = []
    for a, b in combinations([s for s in skills if s["model_invocable"]], 2):
        wa, wb = set(a["words"]), set(b["words"])
        if wa and wb and a["name"] != b["name"]:
            j = len(wa & wb) / len(wa | wb)
            if j >= threshold:
                overlaps.append((round(j, 2), a["name"], b["name"]))
    return dups, sorted(overlaps, reverse=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", action="append", type=Path)
    ap.add_argument("--project", type=Path, default=Path.cwd())
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--threshold", type=float, default=0.30)
    a = ap.parse_args()
    skills = scan(a.root or default_roots(a.project.resolve()))
    dups, overlaps = report(skills, a.threshold)
    summary = {"skills": len(skills), "model_invocable": sum(s["model_invocable"] for s in skills),
               "est_tokens_per_session": sum(s["est_tokens"] for s in skills),
               "duplicate_names": dups, "overlaps": overlaps}
    if a.json:
        print(json.dumps({"summary": summary, "skills": [{k: v for k, v in s.items() if k != "words"} for s in skills]}, indent=1))
        return
    for s in sorted(skills, key=lambda s: -s["est_tokens"]):
        print(f'{s["est_tokens"]:>5}  {"auto" if s["model_invocable"] else "manual":6}  {s["name"]:<38} {s["path"]}')
    print(f'\n{summary["skills"]} skills, {summary["model_invocable"]} model-invocable, '
          f'~{summary["est_tokens_per_session"]} tokens of descriptions per session (estimate)')
    for n, p in dups.items():
        print(f"DUPLICATE NAME {n}: " + " | ".join(p))
    for j, x, y in overlaps:
        print(f"OVERLAP {j:.2f}  {x} <-> {y}")


if __name__ == "__main__":
    main()
