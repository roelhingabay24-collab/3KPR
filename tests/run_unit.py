"""Run every unit test, one process per test class, several at a time. No model calls.

    python tests/run_unit.py [--jobs N]

The same tests as `python -m unittest`; the hook and installer tests mostly wait for processes they
start, so running classes side by side is several times faster. Exit code 1 if anything fails.
"""

import argparse
import os
import re
import subprocess
import sys
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def classes(suite):
    for t in suite:
        if isinstance(t, unittest.TestSuite):
            yield from classes(t)
        else:  # a module that cannot be imported appears as a _FailedTest: run it by name, so it fails
            yield t._testMethodName if type(t).__name__ == "_FailedTest" else f"{type(t).__module__}.{type(t).__qualname__}"


def run(name):
    p = subprocess.run([sys.executable, "-m", "unittest", name], cwd=ROOT, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    m = re.search(r"^Ran (\d+) test", p.stderr, re.M)
    return name, p.returncode, int(m.group(1)) if m else 0, p.stderr


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--jobs", type=int, default=min(8, os.cpu_count() or 2))
    a = ap.parse_args()
    sys.path.insert(0, str(ROOT))
    found = unittest.TestLoader().discover(str(ROOT / "tests"), pattern="test_*.py", top_level_dir=str(ROOT))
    names = sorted(set(classes(found)))
    start, total, failed = time.time(), 0, 0
    with ThreadPoolExecutor(max_workers=a.jobs) as ex:
        for name, code, n, err in ex.map(run, names):
            total += n
            bad = code != 0 or n == 0
            failed += bad
            print(f"{'FAIL' if bad else 'ok':4} {n:3} {name}")
            if bad:
                print(err)
    print(f"{total} tests in {len(names)} classes, {failed} class(es) failed, {time.time() - start:.0f} s")
    return 1 if failed or not names else 0


if __name__ == "__main__":
    sys.exit(main())
