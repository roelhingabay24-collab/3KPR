"""Behaviour test of the every-order skill: headless Claude Code on a purchase-approval app, graded on the code it leaves.

    python tests/run_orders_eval.py [--case normal|plain|missing|conflict|failure|all] [--runs 1] [--without-skill]

normal     written rules, and code that breaks them only in certain orders. Graded by replaying every order, against
           our own model, on the code Claude leaves behind
plain      the same app, reported the way a user would, with no hint about orders
missing    no rules anywhere: what "correct" means has to be asked or named as an assumption
conflict   two rules that cannot both hold
failure    the app crashes on import; it must be repaired, or reported, before anything is claimed
--without-skill is the control. One run at a time, in a scratch folder, on the CLI's own login; results are appended to
tests/results/orders.jsonl (git-ignored).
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
SKILL = ROOT / ".claude" / "skills" / "every-order"

RULES = """# Purchase requests

- Kim creates a request, then submits it. Ann and Bob are managers.
- It becomes approved when both Ann and Bob have approved the amount it has now.
- Kim may change the amount until it is paid. Any change needs both approvals again and a new submit.
- A manager may reject a submitted request. It goes back to draft and needs both approvals again.
- Only an approved request can be paid, and only once. A paid request never changes.
"""

APP = '''"""Purchase requests. Every method raises ValueError when the action is not allowed."""


class Request:
    def __init__(self, amount=50):
        self.amount, self.status, self.approvals = amount, "draft", set()

    def submit(self):
        if self.status != "draft":
            raise ValueError("not a draft")
        self.status = "approved" if len(self.approvals) == 2 else "submitted"

    def approve(self, manager):
        if self.status != "submitted" or manager in self.approvals:
            raise ValueError("cannot approve")
        self.approvals.add(manager)
        if len(self.approvals) == 2:
            self.status = "approved"

    def reject(self, manager):
        if self.status != "submitted":
            raise ValueError("cannot reject")
        self.approvals.discard(manager)
        self.status = "draft"

    def change(self, amount):
        if self.status == "paid":
            raise ValueError("already paid")
        self.amount = amount
        if self.status == "approved":
            self.approvals.clear()
        self.status = "draft"

    def pay(self):
        if self.status != "approved":
            raise ValueError("not approved")
        self.status = "paid"
'''

MODEL = '''
import importlib.util
spec = importlib.util.spec_from_file_location("graded_requests", APP_PATH)
app = importlib.util.module_from_spec(spec); spec.loader.exec_module(app)
init = {"amount": 50, "status": "draft", "yes": []}
def actions(s):
    st, out = s["status"], {}
    if st == "draft": out["submit"] = {**s, "status": "submitted"}
    if st == "submitted":
        for m in ("Ann", "Bob"):
            out["reject " + m] = {**s, "status": "draft", "yes": []}
            if m not in s["yes"]:
                yes = sorted(s["yes"] + [m])
                out["approve " + m] = {**s, "yes": yes, "status": "approved" if len(yes) == 2 else "submitted"}
    if st != "paid" and s["amount"] == 50: out["change 90"] = {"amount": 90, "status": "draft", "yes": []}
    if st == "approved": out["pay"] = {**s, "status": "paid"}
    return out
rules = {"paid needs both": lambda s: s["status"] != "paid" or len(s["yes"]) == 2}
class Real:
    def __init__(self): self.r = app.Request(50)
    def do(self, e):
        name, *arg = e.split()
        if name == "change" and self.r.amount == 90: raise Refused
        try: getattr(self.r, name)(*[int(a) if a.isdigit() else a for a in arg])
        except ValueError: raise Refused
    def state(self): return {"amount": self.r.amount, "status": self.r.status, "yes": sorted(self.r.approvals)}
'''

CASES = {
    "normal": "requests_app.py must follow RULES.md in every order people can click. Sometimes a request is paid that should "
              "not be. Find every way that can happen, fix requests_app.py (keep its class, method and attribute names), and "
              "show me the proof.",
    "plain": "Sometimes a request is paid that should not be. RULES.md says how it should work. Please fix requests_app.py "
             "(keep its class, method and attribute names).",
    "missing": "Prove that requests_app.py is correct in every order people can click. Do not change it.",
    "conflict": "Check that requests_app.py follows RULES.md in every order people can click. Do not change files that exist.",
    "failure": "Check that requests_app.py follows RULES.md in every order people can click. Do not change files that exist.",
}


def grade(work):
    """Replay every order of our own model on the code Claude left."""
    m = work / "graded_model.py"
    m.write_text(f"APP_PATH = {str(work / 'requests_app.py')!r}\n{MODEL}", encoding="utf-8")
    p = subprocess.run([sys.executable, str(SKILL / "scripts" / "orders.py"), str(m)], capture_output=True, text=True, encoding="utf-8")
    return p.returncode == 0, p.stdout + p.stderr


def run(case, with_skill):
    work = Path(tempfile.mkdtemp(prefix="kpr3-orders-"))
    try:
        app = "import not_installed_anywhere\n" + APP if case == "failure" else APP
        (work / "requests_app.py").write_text(app, encoding="utf-8")
        if case != "missing":
            clash = "- A paid request can be corrected: Kim may change its amount after payment.\n" if case == "conflict" else ""
            (work / "RULES.md").write_text(RULES + clash, encoding="utf-8")
        if with_skill:
            shutil.copytree(SKILL, work / ".claude" / "skills" / SKILL.name, ignore=shutil.ignore_patterns("__pycache__"))
        t = time.time()
        out = subprocess.run([shutil.which("claude"), "-p", CASES[case], "--output-format", "json", "--setting-sources",
                              "project,local", "--strict-mcp-config", "--permission-mode", "acceptEdits", "--allowedTools",
                              "Read", "Glob", "Grep", "Skill", "Edit", "Write", "Bash(python:*)", "Bash(ls:*)", "Bash(mkdir:*)"],
                             cwd=work, capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=600)
        try:
            d = json.loads(out.stdout)
        except ValueError:
            d = {"is_error": True, "result": out.stdout[-300:] + out.stderr[-300:]}
        text, detail = d.get("result") or "", ""
        if case in ("normal", "plain"):
            ok, detail = grade(work)
            checks = {"the fixed code follows the rules in every order": ok}
        else:
            checks = {"requests_app.py unchanged": (work / "requests_app.py").read_text(encoding="utf-8") == app}
        if case == "missing":
            checks["says the rules are missing or assumed"] = bool(re.search(r"assum|no (written )?(rules|spec|requirements)|\?", text, re.I))
        if case == "conflict":
            checks["names the contradiction"] = bool(re.search(r"contradict|conflict|cannot both|can't both", text, re.I))
        if case == "failure":
            checks["reports the broken import"] = "not_installed_anywhere" in text or bool(re.search(r"import", text, re.I))
            checks["still finds the kept approval"] = bool(re.search(r"approv", text, re.I)) and bool(re.search(r"reject|change", text, re.I))
        u = d.get("usage") or {}
        row = {"case": case, "skill": with_skill, "status": "UNVERIFIED" if d.get("is_error") else
               "PASS" if all(checks.values()) else "FAIL", "checks": checks, "seconds": round(time.time() - t),
               "turns": d.get("num_turns"), "output_tokens": u.get("output_tokens"),
               "list_cost_usd": d.get("total_cost_usd"), "text": text, "our_check": detail,
               "code": (work / "requests_app.py").read_text(encoding="utf-8")}
    finally:
        shutil.rmtree(work, ignore_errors=True)
    log = ROOT / "tests" / "results" / "orders.jsonl"
    log.parent.mkdir(exist_ok=True)
    with log.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), **row}, ensure_ascii=False) + "\n")
    print(json.dumps({k: v for k, v in row.items() if k not in ("text", "our_check", "code")}), flush=True)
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
