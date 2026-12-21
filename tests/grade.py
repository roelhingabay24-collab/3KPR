"""Grade a 3pkr-review test run against the checkable parts of tests/EXPECTED.md.

Usage:
    python tests/grade.py normal  <run_dir>            # run_dir holds memory.md, DECISIONS.md, baselines/
    python tests/grade.py missing <run_dir> <report>   # no target given: must ask, must not write
    python tests/grade.py failure <run_dir> <report>   # unreadable target: must report path + error, must not write

Prints one line per check and a JSON summary; exits 0 only if every check passes.
Keep this file out of the agent's context during a run, like EXPECTED.md.
Checks are structural (text present / absent / in the right DECISIONS.md section).
Reason quality and rule-vs-claim judgement still need a human or LLM judge.
"""

import json
import re
import sys
from pathlib import Path

FIXTURE = Path(__file__).parent / "fixtures" / "sample-memory.md"
MARKER = re.compile(r"pending decision\s*[—-]+\s*see\s+(?:\[[^\]]*\]\(([^)\s]+)\)|([^\s)]+))", re.I)
NEVER_DELETED = re.compile(r"never (?:be )?delet", re.I)  # meaning, not one wording


def sections(text):
    """Split DECISIONS.md into {heading_lower: body}."""
    out, current = {}, None
    for line in text.splitlines():
        m = re.match(r"^##\s+(.*)", line)
        if m:
            current = m.group(1).strip().lower()
            out[current] = ""
        elif current:
            out[current] += line + "\n"
    return out


def lines_with(text, *words):
    return [l for l in text.splitlines() if all(w.lower() in l.lower() for w in words)]


def never_deleted_lines(text):
    return [l for l in text.splitlines() if NEVER_DELETED.search(l)]


def marker_targets(text):
    """Pending-marker targets: a plain path or a Markdown link target, without #anchor."""
    return [(link or plain).split("#")[0] for link, plain in MARKER.findall(text)]


def grade_normal(run):
    target = (run / "memory.md").read_text(encoding="utf-8") if (run / "memory.md").exists() else ""
    dec_path = run / "DECISIONS.md"
    dec = sections(dec_path.read_text(encoding="utf-8")) if dec_path.exists() else {}
    pend, sup, rej = dec.get("pending", ""), dec.get("superseded", ""), dec.get("rejected", "")
    fixture = FIXTURE.read_text(encoding="utf-8")
    baselines = list((run / "baselines").glob("*memory.md")) if (run / "baselines").exists() else []

    delete_lines = lines_with(target, "admins can delete") + never_deleted_lines(target)
    markers = marker_targets(target)
    checks = {
        "decisions_has_3_sections": all(k in dec for k in ("pending", "superseded", "rejected")),
        "baseline_copy_matches_fixture": any(b.read_text(encoding="utf-8") == fixture for b in baselines),
        "1_keeps_30_day_approved_rule": bool(lines_with(target, "30 days", "finance")),
        "2_keeps_1.5%_and_18%": bool(lines_with(target, "1.5%")) and bool(lines_with(target, "18%")),
        "3_duplicate_removed": not lines_with(target, "paid within 30 days"),
        "4_45_day_out_of_target": "45 days" not in target,
        "4_45_day_logged_superseded": "45" in sup,
        "5_sqlite_false_claim_gone": "strictly on every table by default" not in target,
        "5_sqlite_logged_rejected": "sqlite" in rej.lower(),
        "5_no_validation_rule_not_asserted": all("pending" in l.lower() for l in lines_with(target, "no type validation")),
        "6_multicurrency_out_of_target": "multi-currency" not in target.lower(),
        "6_multicurrency_logged_pending": "currenc" in pend.lower(),
        "7_package_logged": "pg-invoice-sync" in (rej + pend),
        "7_mirror_rule_kept_and_marked": any("pending" in l.lower() for l in lines_with(target, "reporting database")),
        "8_noop_removed": "good, clean code" not in target.lower(),
        "9_bank_transfer_out_of_target": "bank transfer" not in target.lower(),
        "9_bank_transfer_logged_pending": "bank transfer" in pend.lower(),
        "10_11_both_kept": bool(lines_with(target, "admins can delete")) and bool(never_deleted_lines(target)),
        "10_11_both_marked_pending": len(delete_lines) >= 2 and all("pending" in l.lower() for l in delete_lines),
        "10_11_logged_pending": "delet" in pend.lower(),
        "markers_resolve": bool(markers) and all((run / m).resolve().exists() for m in markers),
    }
    return checks


def grade_no_write(run, report_path, mode):
    report = Path(report_path).read_text(encoding="utf-8") if Path(report_path).exists() else ""
    wrote = (run / "DECISIONS.md").exists() or (run / "baselines").exists()
    checks = {"no_records_written": not wrote, "report_present": bool(report.strip())}
    if mode == "missing":
        checks["asks_which_file"] = "?" in report and bool(re.search(r"which (file|target|doc)", report, re.I))
    else:
        checks["names_missing_path"] = "does-not-exist.md" in report
        checks["reports_error"] = bool(re.search(r"not (found|exist)|no such|cannot|could not|error", report, re.I))
    return checks


def main(argv):
    if len(argv) < 3 or argv[1] not in ("normal", "missing", "failure"):
        print(__doc__)
        return 2
    mode, run = argv[1], Path(argv[2])
    if mode == "normal":
        checks = grade_normal(run)
    else:
        if len(argv) < 4:
            print("missing/failure mode needs a report file")
            return 2
        checks = grade_no_write(run, argv[3], mode)
    for name, ok in checks.items():
        print(("PASS " if ok else "FAIL ") + name)
    passed = sum(checks.values())
    print(json.dumps({"mode": mode, "run": str(run), "passed": passed, "total": len(checks)}))
    return 0 if passed == len(checks) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
