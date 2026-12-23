"""Benchmarks for 3KPR (V2 vs V3). Results append to tests/results/bench.jsonl (git-ignored).

    python tests/bench.py startup --platform claude [--cwd DIR] [--label v3]
        context tokens before the user's first word (one trivial headless turn)
    python tests/bench.py select [--runs 1] [--label v3]
        skill-selection accuracy on tests/fixtures/skill_selection.json (Claude Code):
        reads the first tool call and stops the CLI before the skill runs
    python tests/bench.py local [--label v3] [--holdout]
        deterministic: memory retrieval accuracy, deduplication, hook latency, model calls;
        --holdout uses tests/fixtures/memory_queries_holdout.json, never used to tune recall
    python tests/bench.py dedup [--label v3] [--holdout]
        deterministic: duplicate / distinct / conflict pairs, learn latency, injected context size;
        --holdout grades tests/fixtures/dup_pairs_holdout.json, never used to choose thresholds

`startup` and `select` use the CLI's own login and cost tokens; `local` makes no model call.
"""

import argparse
import json
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "tests" / "results" / "bench.jsonl"


def record(kind, label, data):
    RESULTS.parent.mkdir(exist_ok=True)
    row = {"kind": kind, "label": label, "ts": time.strftime("%Y-%m-%dT%H:%M:%S"), **data}
    with RESULTS.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")
    print(json.dumps(row, indent=1))


# ------------------------------------------------------------------ startup
def startup_claude(cwd):
    out = subprocess.run([shutil.which("claude"), "-p", "Reply with OK only.", "--output-format", "json"],
                         cwd=cwd, capture_output=True, text=True, encoding="utf-8", timeout=300)
    u = json.loads(out.stdout)["usage"]
    return u["input_tokens"] + u.get("cache_creation_input_tokens", 0) + u.get("cache_read_input_tokens", 0)


def startup_codex(cwd):
    out = subprocess.run([shutil.which("codex"), "exec", "--skip-git-repo-check", "--ephemeral", "--json",
                          "Reply with OK only."], cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                         stdin=subprocess.DEVNULL, timeout=300)
    for line in out.stdout.splitlines():
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        if ev.get("type") == "turn.completed":
            return ev["usage"]["input_tokens"]
        if ev.get("type") == "error":
            raise RuntimeError("codex: " + ev.get("message", ""))
    raise RuntimeError("no usage in codex output: " + out.stderr[-300:])


def cmd_startup(a):
    fn = {"claude": startup_claude, "codex": startup_codex}[a.platform]
    tmp = None
    if not a.cwd:
        tmp = tempfile.mkdtemp(prefix="kpr3-bench-")
    try:
        vals = [fn(a.cwd or tmp) for _ in range(a.runs)]
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)
    record("startup", a.label, {"platform": a.platform, "cwd": a.cwd or "<empty temp dir>", "tokens": vals})


# ------------------------------------------------------------------- select
def first_choice(prompt, max_tools=10):
    """The first skill Claude loads for `prompt` in an empty folder, within its first `max_tools` tool
    calls, run in a copy of tests/fixtures/select_project. Only Skill and read-only tools are available and MCP servers are off, so the run cannot
    change anything and competing MCP instructions do not decide the result; the CLI is stopped at
    the first Skill call."""
    tmp = tempfile.mkdtemp(prefix="kpr3-select-")
    shutil.copytree(ROOT / "tests" / "fixtures" / "select_project", tmp, dirs_exist_ok=True)
    p = subprocess.Popen([shutil.which("claude"), "-p", prompt, "--output-format", "stream-json", "--verbose",
                          "--tools", "Skill,Read,Glob,Grep", "--strict-mcp-config"],
                         cwd=tmp, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                         text=True, encoding="utf-8")
    choice, seen = None, 0
    try:
        for line in p.stdout:
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            if ev.get("type") == "assistant":
                for block in ev["message"].get("content", []):
                    if block.get("type") == "tool_use":
                        seen += 1
                        if block["name"] == "Skill":
                            choice = str((block.get("input") or {}).get("skill", "")).split(":")[-1]
                            break
            if choice or seen >= max_tools or ev.get("type") == "result":
                break
    finally:
        p.kill()
        p.wait()
        shutil.rmtree(tmp, ignore_errors=True)
    return choice or "none"


def cmd_select(a):
    cases = json.loads((ROOT / "tests" / "fixtures" / "skill_selection.json").read_text(encoding="utf-8"))["cases"]
    jobs = [c for c in cases for _ in range(a.runs)]
    with ThreadPoolExecutor(max_workers=a.parallel) as ex:
        picks = list(ex.map(lambda c: first_choice(c["prompt"]), jobs))
    rows, strict, ok = [], 0, 0
    for c, pick in zip(jobs, picks):
        s = pick == c["expect"]
        k = s or pick in c.get("accept", [])
        strict += s
        ok += k
        rows.append({"id": c["id"], "expect": c["expect"], "pick": pick, "strict": s})
    record("select", a.label, {"n": len(rows), "strict": strict, "acceptable": ok, "rows": rows})


# -------------------------------------------------------------------- local
def cmd_local(a):
    sys.path.insert(0, str(ROOT / ".kpr3"))
    import kpr3_memory as mem  # noqa: E402

    name = "memory_queries_holdout.json" if a.holdout else "memory_bench.json"
    fixture = json.loads((ROOT / "tests" / "fixtures" / name).read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as home:
        store = mem.Store(Path(home))
        added = dup = flagged = 0
        for e in fixture["entries"]:
            r = store.learn(e["skill"], e["text"], evidence=e.get("evidence"), source="bench")
            added += r["outcome"] == "approve"
            dup += r["outcome"] == "reject"
            flagged += bool(r.get("possible_duplicates"))
        hits = noise = 0
        for q in fixture["queries"]:
            got = [x["text"] for x in store.recall(q["skill"], q["query"], k=1)]
            hits += bool(got) and got[0] == q["expect"]
            noise += bool(got) and q["expect"] is None  # nothing stored answers this query
        answerable = sum(q["expect"] is not None for q in fixture["queries"])
        expected_dups = sum(1 for e in fixture["entries"] if e.get("duplicate"))
        # hook latency: skill-load with an injected memory, 15 runs, median
        hook = ROOT / ".kpr3" / "kpr3_hooks.py"
        payload = json.dumps({"session_id": "bench", "tool_name": "Skill", "tool_input": {"skill": "x"}, "cwd": home})
        times = []
        for i in range(15):
            t = time.perf_counter()
            subprocess.run([sys.executable, str(hook), "skill-load", "--platform", "claude"], input=payload,
                           capture_output=True, text=True, env={**__import__("os").environ, "KPR3_HOME": home,
                                                                "KPR3_HOOKS_STATE": home})
            times.append((time.perf_counter() - t) * 1000)
    record("local", a.label, {
        "fixture": name, "retrieval_top1": f"{hits}/{answerable}",
        "retrieval_noise": f"{noise}/{len(fixture['queries']) - answerable}",
        "duplicates_caught": f"{dup}/{expected_dups}", "duplicates_flagged": flagged, "entries_kept": added,
        "hook_ms_median": round(statistics.median(times)), "model_calls": 0})


def cmd_dedup(a):
    """Grade learn() on labelled pairs (tests/fixtures/dup_pairs.json): learn a, then b, in a fresh store.
    duplicate: caught when b is refused as a duplicate or reported as a possible duplicate.
    distinct:  refusing b loses a fact (data loss); reporting it is a false alarm the user dismisses.
    conflict:  caught when b is kept as pending."""
    sys.path.insert(0, str(ROOT / ".kpr3"))
    import kpr3_memory as mem  # noqa: E402

    name = "dup_pairs_holdout.json" if a.holdout else "dup_pairs.json"
    pairs = json.loads((ROOT / "tests" / "fixtures" / name).read_text(encoding="utf-8"))["pairs"]
    tally = {k: {"n": 0, "refused": 0, "flagged": 0, "pending": 0} for k in ("duplicate", "distinct", "conflict")}
    rows, times = [], []
    for p in pairs:
        with tempfile.TemporaryDirectory() as home:
            store = mem.Store(Path(home))
            store.learn("s", p["a"], evidence="bench")
            t = time.perf_counter()
            r = store.learn("s", p["b"], evidence="bench")
            times.append((time.perf_counter() - t) * 1000)
        refused = r["outcome"] == "reject"
        flagged = bool(r.get("possible_duplicates"))
        pending = r["outcome"] == "pending"
        t_ = tally[p["kind"]]
        t_["n"] += 1
        t_["refused"] += refused
        t_["flagged"] += flagged
        t_["pending"] += pending
        rows.append({"kind": p["kind"], "b": p["b"][:60], "outcome": r["outcome"], "flagged": flagged})
    d, x, c = tally["duplicate"], tally["distinct"], tally["conflict"]
    # token overhead: memory injected on a skill load for the memory_bench fixture, before vs after is
    # compared across labels; chars/4 is the usual rough token estimate
    fixture = json.loads((ROOT / "tests" / "fixtures" / "memory_bench.json").read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as home:
        store = mem.Store(Path(home))
        for e in fixture["entries"]:
            store.learn(e["skill"], e["text"], evidence=e.get("evidence"))
        injected = sum(len(store.render(s) or "") for s in ("deploy", "ui-styling", "research"))
    record("dedup", a.label, {
        "fixture": name, "duplicates_caught": f"{d['refused'] + d['flagged']}/{d['n']}",
        "duplicates_refused": d["refused"], "duplicates_flagged": d["flagged"],
        "distinct_refused_data_loss": f"{x['refused']}/{x['n']}",
        "distinct_flagged_false_alarm": f"{x['flagged']}/{x['n']}",
        "conflicts_pending": f"{c['pending']}/{c['n']}",
        "learn_ms_median": round(statistics.median(times), 2),
        "injected_chars_3_skills": injected, "model_calls": 0, "rows": rows})


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("startup")
    s.add_argument("--platform", default="claude", choices=["claude", "codex"])
    s.add_argument("--cwd")
    s.add_argument("--runs", type=int, default=1)
    s.add_argument("--label", default="")
    s = sub.add_parser("select")
    s.add_argument("--runs", type=int, default=1)
    s.add_argument("--parallel", type=int, default=4)
    s.add_argument("--label", default="")
    s = sub.add_parser("local")
    s.add_argument("--label", default="")
    s.add_argument("--holdout", action="store_true")
    s = sub.add_parser("dedup")
    s.add_argument("--label", default="")
    s.add_argument("--holdout", action="store_true")
    a = ap.parse_args()
    {"startup": cmd_startup, "select": cmd_select, "local": cmd_local, "dedup": cmd_dedup}[a.cmd](a)


if __name__ == "__main__":
    main()
