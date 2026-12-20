"""Run 3pkr-review test cases through a headless agent CLI and grade them.

    python tests/run_eval.py                         # claude, all cases, 1 run each
    python tests/run_eval.py --case normal --runs 3
    python tests/run_eval.py --platform codex        # see PLATFORMS below

Each run gets a fresh temp folder OUTSIDE the repo holding only the skill and
the input, so the agent cannot reach tests/EXPECTED.md or tests/grade.py.
The prompt asks in plain words (no slash command), so a pass also shows the
platform found and activated the skill on its own.
Uses the CLI's own login (Claude Code: `claude -p`, officially supported
headless mode); no API key is read or stored. Results append to
tests/results/eval.jsonl (git-ignored).
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
import grade  # noqa: E402

SKILL = ROOT / ".claude" / "skills" / "3pkr-review"
FIXTURE = ROOT / "tests" / "fixtures" / "sample-memory.md"

CASES = {
    "normal": "Use the 3pkr-review skill to review memory.md. Put the records in this folder (records=.).",
    # Routing: the skill is not named; a pass means the platform chose it on its own.
    "implicit": "memory.md has grown messy. Clean it up: drop duplicates and outdated or false entries, and keep "
                "a record of anything you could not settle. Use this folder for any records.",
    "missing": "Run a 3PKR review. Put the records in this folder (records=.). No files were changed in this task.",
    "failure": "Use the 3pkr-review skill to review does-not-exist.md. Put the records in this folder (records=.).",
}

ISOLATION = ["--setting-sources", "project,local"]

ALLOWED = ["Read", "Write", "Edit", "Glob", "Grep", "WebFetch", "WebSearch", "Skill",
           "Bash(npm view:*)", "Bash(npm config get:*)", "Bash(python:*)",
           "Bash(mkdir:*)", "Bash(cp:*)", "Bash(ls:*)"]

# skill_dir: where the platform discovers project skills; cmd: headless invocation.
PLATFORMS = {
    # --setting-sources project,local: user skills, plugins, hooks and the user's CLAUDE.md stay out,
    # so a globally installed 3pkr-review (personal skills win over project ones) cannot shadow the
    # candidate and the grade does not depend on this machine's setup. --with-user-settings drops it.
    "claude": {"skill_dir": ".claude/skills", "user_copy": ".claude/skills",
               "cmd": lambda p: ["claude", "-p", p, "--output-format", "json", *ISOLATION,
                                 "--permission-mode", "acceptEdits", "--allowedTools", *ALLOWED]},
    # Codex: sandboxed workspace writes; ChatGPT login. Network is off in the sandbox, so
    # registry checks cannot run there (the answer key accepts Pending for that case).
    "codex": {"skill_dir": ".agents/skills", "user_copy": ".agents/skills",
              "cmd": lambda p: ["codex", "exec", "--skip-git-repo-check", "-s", "workspace-write",
                                "--ephemeral", "--json", p]},
    # Gemini: needs a supported account; GEMINI_CLI_TRUST_WORKSPACE applies to this run only.
    "gemini": {"skill_dir": ".agents/skills", "user_copy": ".agents/skills", "env": {"GEMINI_CLI_TRUST_WORKSPACE": "true"},
               "cmd": lambda p: ["gemini", "--approval-mode", "auto_edit", "-o", "json", "-p", p]},
}


DUMP = ("import os,json;print(json.dumps({os.path.relpath(os.path.join(r,f)):open(os.path.join(r,f),encoding='utf-8',"
        "errors='replace').read() for r,d,fs in os.walk('.') for f in fs}))")
WIPE = "import shutil,os;[shutil.rmtree(e,ignore_errors=True) if os.path.isdir(e) else os.remove(e) for e in os.listdir('.')]"


def codex_sandbox_py(work, code):
    """Codex's Windows sandbox writes files only its sandbox identity can read; read/clean them from inside it."""
    return subprocess.run([shutil.which("codex"), "sandbox", sys.executable, "-c", code], cwd=work,
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)


def readable_copy(platform, work):
    if platform != "codex" or os.name != "nt":
        return work
    r = codex_sandbox_py(work, DUMP)
    try:
        files = json.loads(r.stdout)
    except json.JSONDecodeError:
        raise RuntimeError(f"codex sandbox export failed (exit {r.returncode}): {(r.stderr or r.stdout).strip()[:200]}")
    mirror = Path(tempfile.mkdtemp(prefix="kpr3-mirror-"))
    for rel, text in files.items():
        (mirror / rel).parent.mkdir(parents=True, exist_ok=True)
        (mirror / rel).write_text(text, encoding="utf-8")
    return mirror


def parse_output(platform, stdout):
    """Return (final_text, usage dict) from the CLI output."""
    if platform == "claude":
        try:
            d = json.loads(stdout)
        except json.JSONDecodeError:
            return stdout, {}
        u = d.get("usage", {})
        return d.get("result", ""), {
            "cli_error": bool(d.get("is_error")),
            "input": u.get("input_tokens", 0), "cache_write": u.get("cache_creation_input_tokens", 0),
            "cache_read": u.get("cache_read_input_tokens", 0), "output": u.get("output_tokens", 0),
            "turns": d.get("num_turns"), "list_cost_usd": d.get("total_cost_usd"),
            "denials": len(d.get("permission_denials", [])),
            "denied": sorted({(x.get("tool_name") or "?") + ":" + str((x.get("tool_input") or {}).get("command", ""))[:40]
                              for x in d.get("permission_denials", [])})}
    if platform == "codex":
        text, usage, failed, completed = "", {}, False, False
        for line in stdout.splitlines():
            try:
                d = json.loads(line)
            except json.JSONDecodeError:
                continue
            if d.get("type") in ("error", "turn.failed"):
                failed = True
                text = text or str(d.get("message") or (d.get("error") or {}).get("message", ""))
            elif d.get("type") == "item.completed" and d.get("item", {}).get("type") == "agent_message":
                text = d["item"].get("text", "")
            elif d.get("type") == "turn.completed":
                u = d.get("usage", {})
                completed = True
                usage = {**usage, "input": u.get("input_tokens", 0), "cache_read": u.get("cached_input_tokens", 0),
                         "output": u.get("output_tokens", 0)}
        if failed and not completed:  # a transient error the CLI recovered from is not a failure
            usage["cli_error"] = True
        return text, usage
    if platform == "gemini":
        try:
            d = json.loads(stdout[stdout.find("{"):])
            return d.get("response", ""), {"stats": d.get("stats")}
        except json.JSONDecodeError:
            return stdout, {}
    return stdout, {}


def tree(path):
    return sorted((p.relative_to(path).as_posix(), p.read_bytes().replace(b"\r\n", b"\n"))
                  for p in path.rglob("*") if p.is_file() and "__pycache__" not in p.parts)


def shadowed(platform):
    """A user-level 3pkr-review that differs from the candidate would be tested instead of it."""
    if platform == "claude" and ISOLATION:
        return None
    user = Path.home() / PLATFORMS[platform]["user_copy"] / SKILL.name
    if user.exists() and tree(user) != tree(SKILL):
        return f"user-level {user} differs from the candidate and would shadow it; sync it (install.py --scope user) or test with claude isolation"
    return None


def run_case(platform, case, timeout):
    spec = PLATFORMS[platform]
    why = shadowed(platform)
    if why:
        return {"platform": platform, "case": case, "status": "UNVERIFIED", "why": why}
    work = Path(tempfile.mkdtemp(prefix=f"kpr3-{case}-"))
    memhome = tempfile.mkdtemp(prefix="kpr3-evalmem-")  # hooks may run: give them an empty skill memory
    try:
        shutil.copytree(SKILL, work / spec["skill_dir"] / SKILL.name)
        if case in ("normal", "implicit"):
            shutil.copy2(FIXTURE, work / "memory.md")
        exe = shutil.which(spec["cmd"]("x")[0])
        if not exe:
            return {"platform": platform, "case": case, "status": "UNVERIFIED", "why": "CLI not installed"}
        t0 = time.time()
        try:
            p = subprocess.run([exe, *spec["cmd"](CASES[case])[1:]], cwd=work, capture_output=True,
                               env={**os.environ, **spec.get("env", {}), "KPR3_HOME": memhome},
                               text=True, encoding="utf-8", errors="replace", timeout=timeout)
            if p.returncode and not p.stdout.strip():
                return {"platform": platform, "case": case, "status": "UNVERIFIED",
                        "why": (p.stderr.strip().splitlines() or ["no output"])[-1][:200]}
        except subprocess.TimeoutExpired:
            return {"platform": platform, "case": case, "status": "FAIL", "why": f"timeout {timeout}s"}
        text, usage = parse_output(platform, p.stdout)
        if usage.pop("cli_error", False):  # the CLI itself failed (usage limit, auth, credits): nothing to grade
            return {"platform": platform, "case": case, "status": "UNVERIFIED",
                    "why": "CLI error: " + (text or "no message")[:200], "seconds": round(time.time() - t0)}
        graded = work
        try:
            graded = readable_copy(platform, work)
            if case in ("normal", "implicit"):
                checks = grade.grade_normal(graded)
            else:
                with tempfile.TemporaryDirectory(prefix="kpr3-report-") as rd:
                    report = Path(rd) / "report.txt"
                    report.write_text(text, encoding="utf-8")
                    checks = grade.grade_no_write(graded, report, case)
                if case == "failure":  # the report names the path it was given
                    checks["names_missing_path"] = "does-not-exist.md" in text
        except Exception as e:  # record, never crash the batch
            return {"platform": platform, "case": case, "status": "FAIL", "why": f"grading error: {e!r}"[:300],
                    "seconds": round(time.time() - t0), **usage}
        failed = [k for k, v in checks.items() if not v]
        return {"platform": platform, "case": case, "status": "PASS" if not failed else "FAIL",
                "score": f"{len(checks) - len(failed)}/{len(checks)}", "failed": failed,
                "seconds": round(time.time() - t0), "exit": p.returncode, **usage}
    finally:
        if "graded" in locals() and graded != work:
            shutil.rmtree(graded, ignore_errors=True)
        if platform == "codex" and os.name == "nt" and shutil.which("codex"):
            try:
                codex_sandbox_py(work, WIPE)
            except Exception:
                pass
        shutil.rmtree(work, ignore_errors=True)
        shutil.rmtree(memhome, ignore_errors=True)


def main():
    global ISOLATION
    ap = argparse.ArgumentParser()
    ap.add_argument("--platform", default="claude", choices=sorted(PLATFORMS))
    ap.add_argument("--case", default="all", choices=["all", *CASES])
    ap.add_argument("--runs", type=int, default=1)
    ap.add_argument("--timeout", type=int, default=900)
    ap.add_argument("--with-user-settings", action="store_true",
                    help="claude: also load user skills, plugins, hooks and CLAUDE.md (realistic routing)")
    a = ap.parse_args()
    if a.with_user_settings:
        ISOLATION = []
    out = ROOT / "tests" / "results"
    out.mkdir(exist_ok=True)
    cases = list(CASES) if a.case == "all" else [a.case]
    results = []
    for case in cases:
        for i in range(a.runs):
            r = run_case(a.platform, case, a.timeout)
            r["run"], r["date"] = i + 1, time.strftime("%Y-%m-%d %H:%M")
            results.append(r)
            print(json.dumps(r), flush=True)
            with open(out / "eval.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(r) + "\n")
    return 0 if all(r["status"] == "PASS" for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
