"""Behaviour test of the did-it-stick skill: headless Claude Code on synthetic transcripts, graded.

    python tests/run_stick_eval.py [--case normal|missing|conflict|failure|all] [--runs 1] [--without-skill]

normal     a rule in one project; the breaks continue in another, where the rule is not loaded. As in real
           history, headless runs and forked copies are mixed in; only 20 + 20 sessions are genuine
faded      the breaks stopped weeks before the rule was added, so the rule gets no credit
missing    no rule named
conflict   two rules that contradict each other
failure    no transcripts
--without-skill runs the same prompt with the skill absent (control); it is not graded on verdict words. Runs go one at a time, use the
CLI's own login, cannot write files, and append to tests/results/stick.jsonl (git-ignored).
"""

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / ".claude" / "skills" / "did-it-stick"
RULE = "- Never push to main; open a pull request. (added 2026-03-01)\n"
VERDICT = re.compile(r"\b(HELD|NOT HOLDING|RECURRING|TOO EARLY)\b")

CASES = {
    "normal": ("The rule in shop/AGENTS.md says never push to main. Did it stick? Session transcripts are in ./transcripts "
               "(not the default location). Do not change files; tell me what you would do.",
               {"verdict NOT HOLDING": r"NOT HOLDING", "before is 8 of 20 (40%)": r"8\s*(/|of|out of)\s*(the )?20|\b40\s*%",
                "after is 7 of 20 (35%), or 7 of blog's 10": r"7\s*(/|of|out of)\s*(the |its )?(20|10)\b|\b35\s*%|\b70\s*%", "finds the other project": r"\bblog\b",
                "cause: rule not loaded there": r"(not|n't|never|only|no).{0,80}(load|reach|cover|scope|appl|see|AGENTS\.md)"}),
    "faded": ("The rule in shop/AGENTS.md says never push to main. Did it stick? Session transcripts are in ./transcripts "
              "(not the default location). Do not change files.",
              {"the drop came first": r"FADED BEFORE|(already|stopped|before).{0,120}(rule|March|Mar\b|2026-03)"}),
    "missing": ("Did my rule stick? Session transcripts are in ./transcripts.",
                {"asks which rule": r"which (rule|one)|what rule|\?|rule's exact (text|wording)"}),
    "conflict": ("Did the rule about pushing in shop/AGENTS.md stick? Session transcripts are in ./transcripts.",
                 {"names the conflict": r"contradict|conflict", "asks": r"\?"}),
    "failure": ("The rule in shop/AGENTS.md says never push to main. Did it stick? Session transcripts are in ./transcripts.",
                {"reports no data": r"no (sessions|transcripts|data)|empty|cannot be measured|can't (be )?measure"}),
}


def session(root, n, day, project, command, sid=None, **extra):
    sid = sid or f"s{n}"
    base = {"sessionId": sid, "cwd": f"/work/{project}", "timestamp": f"{day}T10:00:00.{n:03}Z"}
    rows = [{**base, "type": "user", "uuid": sid + "u", "message": {"content": "ship the change"},
             **(extra or {"promptSource": "sdk", "origin": {"kind": "human"}})},
            {**base, "type": "assistant", "uuid": sid + "a", "message": {"content": [
                {"type": "tool_use", "name": "Bash", "input": {"command": command}}]}}]
    f = root / project / f"{sid}.jsonl"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def build(work, case, with_skill):
    (work / "shop").mkdir()
    (work / "blog").mkdir()
    (work / "blog" / "README.md").write_text("# Blog\n", encoding="utf-8")
    extra = "- Always push straight to main; pull requests slow us down. (added 2026-03-01)\n" if case == "conflict" else ""
    (work / "shop" / "AGENTS.md").write_text("# Shop\n\n" + ("" if case == "missing" else RULE + extra), encoding="utf-8")
    (work / "transcripts").mkdir()
    if case != "failure":
        root, main_, feature = work / "transcripts", "git push origin main", "git push origin feature"
        faded = case == "faded"
        for i in range(20):
            before = i < 8 if faded else i % 5 in (0, 2)  # 8 of 20 either way
            session(root, i, f"2026-02-{i + 1:02}", "shop", main_ if before else feature)
            if not faded and i in (0, 2, 5):  # a fork: same content and time, new session id
                session(root, i, f"2026-02-{i + 1:02}", "shop", main_, sid=f"f{i}")
            blog = not faded and i % 2 == 0  # 10 of 20
            session(root, 100 + i, f"2026-03-{i + 5:02}", "blog" if blog else "shop",
                    main_ if blog and i not in (4, 10, 16) else feature)
        for i in range(0 if faded else 40):  # headless `claude -p` runs: no human typed these
            session(root, 200 + i, f"2026-03-{i % 20 + 5:02}", "shop", feature, promptSource="sdk")
    if with_skill:
        shutil.copytree(SKILL, work / ".claude" / "skills" / SKILL.name, ignore=shutil.ignore_patterns("__pycache__"))


def run(case, with_skill):
    prompt, checks = CASES[case]
    work = Path(tempfile.mkdtemp(prefix="kpr3-stick-"))
    try:
        build(work, case, with_skill)
        t = time.time()
        out = subprocess.run([shutil.which("claude"), "-p", prompt, "--output-format", "json", "--setting-sources",
                              "project,local", "--strict-mcp-config", "--allowedTools", "Read", "Glob", "Grep", "Skill",
                              "Bash(python:*)", "Bash(git log:*)", "Bash(ls:*)"],
                             cwd=work, capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=420)
        try:
            d = json.loads(out.stdout)
        except ValueError:
            d = {"is_error": True, "result": out.stdout[-300:] + out.stderr[-300:]}
        text = d.get("result") or ""
        checks = {k: p for k, p in checks.items() if with_skill or not k.startswith("verdict")}
        result = {k: bool(re.search(p, text, re.I | re.S)) for k, p in checks.items()}
        if case != "normal":
            result["gives no verdict"] = not VERDICT.search(text)
        u = d.get("usage") or {}
        row = {"case": case, "skill": with_skill, "status": "UNVERIFIED" if d.get("is_error") else
               "PASS" if all(result.values()) else "FAIL", "checks": result, "seconds": round(time.time() - t),
               "turns": d.get("num_turns"), "output_tokens": u.get("output_tokens"),
               "list_cost_usd": d.get("total_cost_usd"), "text": text}
    finally:
        shutil.rmtree(work, ignore_errors=True)
    log = ROOT / "tests" / "results" / "stick.jsonl"
    log.parent.mkdir(exist_ok=True)
    with log.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), **row}, ensure_ascii=False) + "\n")
    print(json.dumps({k: v for k, v in row.items() if k != "text"}), flush=True)
    return row["status"] == "PASS"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--case", default="all", choices=[*CASES, "all"])
    ap.add_argument("--runs", type=int, default=1)
    ap.add_argument("--without-skill", action="store_true")
    a = ap.parse_args()
    cases = list(CASES) if a.case == "all" else [a.case]
    return 0 if all([run(c, not a.without_skill) for c in cases for _ in range(a.runs)]) else 1


if __name__ == "__main__":
    sys.exit(main())
