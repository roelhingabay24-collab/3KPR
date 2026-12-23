"""Did a rule stop the problem it was written for? Compare sessions before and after it was added.

    python stick.py --since 2026-01-31[THH:MM] --match  "regex"   the user saying it again
    python stick.py --since 2026-01-31[THH:MM] --action "regex"   the agent doing it: "<tool name> <input JSON>"
        [--days N] [--project TEXT] [--examples N] [--json] [--root DIR]

Reads Claude Code transcripts (~/.claude/projects). Read-only, no network, no model call, standard
library only. The unit is a session with at least one message typed by the user; a session counts
once however often the problem appears in it. The verdict uses Fisher's exact test (one-sided, 5%).
Exit codes: 0 measured, 2 bad input or no data.
"""

import argparse
import json
import re
import sys
from collections import Counter
from datetime import datetime, timedelta
from math import comb
from pathlib import Path

ALPHA = 0.05
TAGGED = re.compile(r"<([a-zA-Z_-]+)[^>]*>.*?</\1>", re.S)  # context the editor or harness adds to a message


def when(text):
    t = datetime.fromisoformat(text.replace("Z", "+00:00"))
    return t if t.tzinfo else t.astimezone()  # a date without a zone is local time


def typed_text(d):
    """The text a person typed, or None for tool results, notifications, summaries and agent traffic."""
    if d.get("type") != "user" or d.get("isMeta") or d.get("isSidechain") or d.get("isCompactSummary"):
        return None
    kind = (d.get("origin") or {}).get("kind")
    if kind not in (None, "human") or (kind is None and d.get("promptSource") == "sdk"):
        return None  # notifications, other agents, and headless `claude -p` runs
    c = (d.get("message") or {}).get("content")
    if isinstance(c, list):
        if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in c):
            return None
        c = "\n".join(b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text")
    text = TAGGED.sub("", c).strip() if isinstance(c, str) else ""
    return None if not text or text.startswith("[Request interrupted") else text


def actions(d):
    if d.get("type") != "assistant" or d.get("isSidechain"):
        return
    for b in (d.get("message") or {}).get("content") or []:
        if isinstance(b, dict) and b.get("type") == "tool_use":
            yield f"{b.get('name')} {json.dumps(b.get('input') or {}, ensure_ascii=False)}"


def rows(root):
    """(time, session, project, 'typed' | 'action', text), each once (resumed and forked sessions copy history)."""
    seen = set()
    for f in sorted(root.rglob("*.jsonl"), key=lambda f: f.stat().st_mtime):  # the original before its copies
        if "subagents" in f.parts:
            continue
        with f.open(encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if '"user"' not in line and '"tool_use"' not in line:
                    continue
                try:
                    d = json.loads(line)
                    t = when(d["timestamp"])
                except (ValueError, KeyError, TypeError, AttributeError):
                    continue
                session, project = d.get("sessionId") or f.stem, Path(str(d.get("cwd") or f.parent.name)).name
                text = typed_text(d)
                for item in ([("typed", text)] if text else []) + [("action", a) for a in actions(d)]:
                    if (t, item) not in seen:  # a copy keeps the time, not always the session or message id
                        seen.add((t, item))
                        yield t, session, project, *item


def p_drop(b_hit, b_n, a_hit, a_n):
    """Chance of a_hit or fewer 'after' sessions with the problem if the rule had changed nothing."""
    hits, n = b_hit + a_hit, b_n + a_n
    return sum(comb(a_n, k) * comb(b_n, hits - k) for k in range(a_hit + 1) if 0 <= hits - k <= b_n) / comb(n, hits)


def verdict(b_hit, b_n, a_hit, a_n):
    if not b_hit:
        return "NO BASELINE", "the problem does not appear before the rule was added"
    if a_n and p_drop(b_hit, b_n, a_hit, a_n) <= ALPHA:
        return "HELD", "clearly fewer sessions have the problem"
    if a_n and p_drop(b_hit, b_n, 0, a_n) <= ALPHA:
        return "NOT HOLDING", "there are enough sessions to show a drop, and they do not show one"
    need = next((n for n in range(a_n + 1, 2001) if p_drop(b_hit, b_n, 0, n) <= ALPHA), None)
    wait = f"{need - a_n} more sessions without a repeat" if need else "more history than this baseline allows"
    if a_hit:
        return "RECURRING", "it came back; too few sessions to compare rates"
    return "TOO EARLY", f"no repeat yet, but that could be chance; needs {wait}"


def halves(order, hit):
    """(problem sessions, sessions) for the older and the newer half of the sessions before the rule."""
    cut = len(order) // 2
    return [(sum(s in hit for s in part), len(part)) for part in (order[:cut], order[cut:])]


def measure(root, since, match=None, action=None, days=None, project=None):
    pattern, kind = (re.compile(match, re.I), "typed") if match else (re.compile(action, re.I), "action")
    sessions, hit, found, first = {"before": set(), "after": set()}, {"before": set(), "after": set()}, [], None
    typed, acted, start = set(), {}, {}
    for t, session, proj, k, text in rows(root):
        if project and project.lower() not in proj.lower():
            continue
        if days and abs(t - since) > timedelta(days=days):
            continue
        side = "after" if t >= since else "before"
        first = min(first or t, t)
        start[session] = min(start.get(session, t), t)
        if k == "typed":
            typed.add((side, session))
        if k == kind and (m := pattern.search(text)):
            s = max(0, m.start() - 60)
            snippet = " ".join(text[s:m.end() + 100].split())
            # a message sent while the agent works can be logged several times under new ids
            acted.setdefault((session, side, t.strftime("%Y%m%d%H%M"), snippet), (t, side, session, proj, snippet))
    for side, session in typed:
        sessions[side].add(session)
    for t, side, session, proj, text in acted.values():
        if session in sessions[side]:  # headless or agent-only activity has no typed message
            hit[side].add(session)
            found.append({"date": t.astimezone().strftime("%Y-%m-%d %H:%M"), "side": side, "project": proj, "text": text})
    n = {s: (len(hit[s]), len(sessions[s])) for s in sessions}
    v, why = verdict(*n["before"], *n["after"])
    older, newer = halves(sorted(sessions["before"], key=start.get), hit["before"])
    if v == "HELD" and older[0] and p_drop(*older, *newer) <= ALPHA:
        v, why = "FADED BEFORE", "the problem was already going away before the rule was added; the rule gets no credit"
    return {"verdict": v, "why": why, "since": since.isoformat(), "history_from": first and first.date().isoformat(),
            "before": n["before"], "after": n["after"], "before_halves": [older, newer],
            "p": round(p_drop(*n["before"], *n["after"]), 4) if n["before"][0] and n["after"][1] else None,
            "by_project": {s: dict(Counter(x["project"] for x in found if x["side"] == s)) for s in sessions},
            "matches": sorted(found, key=lambda x: x["date"])}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--since", required=True)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--match")
    g.add_argument("--action")
    ap.add_argument("--days", type=int)
    ap.add_argument("--project")
    ap.add_argument("--examples", type=int, default=12, help="examples to print per side (default 12)")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--root", type=Path, default=Path.home() / ".claude" / "projects")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        since = when(a.since)
        r = measure(a.root, since, a.match, a.action, a.days, a.project)
    except (ValueError, re.error) as e:
        print(f"error: bad --since or regular expression: {e}", file=sys.stderr)
        return 2
    if not r["before"][1] + r["after"][1]:
        print(f"error: no sessions with typed messages under {a.root}", file=sys.stderr)
        return 2
    if a.json:
        print(json.dumps(r, indent=1, ensure_ascii=False))
        return 0
    print(f"{r['verdict']}: {r['why']}")
    for s in ("before", "after"):
        h, n = r[s]
        print(f"  {s:6} {h}/{n} sessions" + (f" ({100 * h / n:.0f}%)" if n else "")
              + f"  by project (matches): {r['by_project'][s] or '-'}")
    (h1, n1), (h2, n2) = r["before_halves"]
    print(f"  before the rule: older half {h1}/{n1}, newer half {h2}/{n2}")
    print(f"  history starts {r['history_from']}; p={r['p']}")
    for s in ("before", "after"):
        ex = [x for x in r["matches"] if x["side"] == s]
        shown = ex[-a.examples:] if a.examples else []
        print(f"\n{s}: {len(ex)} matches" + (f", last {len(shown)} shown" if len(shown) < len(ex) else ""))
        for x in shown:
            print(f"  {x['date']} [{x['project']}] {x['text']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
