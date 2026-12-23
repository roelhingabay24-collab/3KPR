"""Did everything the app said it saved really get saved? Attack a test copy, then read it all back.

    python prove.py --test-copy --save "node cli.js add {value}" --read "node cli.js list" [options]

    --save CMD     saves one item; {value} is its text, {key} a unique id
    --read CMD     prints everything stored; with {key} or {value} it is run once per item instead
    --ack REGEX    a save counts as acknowledged only if its output matches (default: exit code 0)
    --file PATH    the store, if it is one plain file: adds the "damaged" attack (the file is cut mid-record)
    --writers N    simultaneous saves (default 8)      --rounds N   rounds of them (default 5)
    --kills N      saves killed part-way (default 12)  --settle S   seconds to wait before reading back
    --only LIST    comma list of: together, killed, text, damaged

Method: every item is unique, so each acknowledged item must appear in the final read (the "set" test
Jepsen uses on databases). Commands run without a shell, so killing a save kills that program only.
Exit: 0 PASS, 1 data lost, changed or unreadable, 2 setup wrong or an attack proved nothing.
Standard library only.
"""

import argparse
import json
import re
import shlex
import shutil
import subprocess
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

TEXTS = {
    "accents and arrows": "caf\u00e9 \u2192 na\u00efve \u20ac",
    "emoji": "ok \U0001F44D\U0001F3FD done",
    "Arabic and Chinese": "\u0645\u0631\u062d\u0628\u0627 \u4f60\u597d",
    "double quotes": 'say "yes" now',
    "single quote": "it's O'Brien",
    "backslashes": "C:\\new\\table",
    "percent and braces": "100% {x} %s ${HOME}",
    "markup": "<b>bold</b> & more",
    "SQL characters": "a'); DROP TABLE t;--",
    "comma and semicolon": "one, two; three",
    "line break": "first\nsecond",
    "edge spaces": "  padded  ",
    "2,000 characters": "long " * 400,
}


class SetupError(Exception):
    pass


class App:
    def __init__(self, save, read, ack=None, timeout=30):
        self.save_cmd, self.read_cmd = shlex.split(save), shlex.split(read)
        if not any("{value}" in p for p in self.save_cmd):
            raise SetupError("--save needs {value}")
        self.per_item = any("{key}" in p or "{value}" in p for p in self.read_cmd)
        self.ack, self.timeout = re.compile(ack) if ack else None, timeout
        for cmd in (self.save_cmd, self.read_cmd):
            cmd[0] = shutil.which(cmd[0]) or cmd[0]

    @staticmethod
    def fill(cmd, item):
        return [p.replace("{key}", item["key"]).replace("{value}", item["value"]) for p in cmd]

    def start(self, item):
        try:
            return subprocess.Popen(self.fill(self.save_cmd, item), stdin=subprocess.DEVNULL,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        except (OSError, ValueError) as e:
            raise SetupError(f"cannot run the save command: {e}")

    def acknowledged(self, code, out):
        return code == 0 and (not self.ack or bool(self.ack.search(out.decode("utf-8", "replace"))))

    def save(self, item):
        p = self.start(item)
        try:
            out, _ = p.communicate(timeout=self.timeout)
        except subprocess.TimeoutExpired:
            p.kill()
            p.communicate()
            item["ack"] = False
            return item
        item["ack"], item["out"] = self.acknowledged(p.returncode, out), out.decode("utf-8", "replace")
        return item

    def read(self, item=None):
        try:
            p = subprocess.run(self.fill(self.read_cmd, item) if item else self.read_cmd, stdin=subprocess.DEVNULL,
                               capture_output=True, timeout=self.timeout)
        except subprocess.TimeoutExpired:
            return None, "the read timed out"
        except OSError as e:
            raise SetupError(f"cannot run the read command: {e}")
        return (None, p.stderr.decode("utf-8", "replace").strip()[-300:] or f"exit code {p.returncode}") \
            if p.returncode else (p.stdout.decode("utf-8", "replace"), None)

    def check(self, items):
        """Sort acknowledged items into kept, changed and lost."""
        result = {"acked": [i for i in items if i["ack"]], "refused": [i for i in items if not i["ack"]],
                  "lost": [], "changed": [], "unreadable": [], "tidied": [], "read_error": None}
        whole, err = (None, None) if self.per_item else self.read()
        for i in result["acked"]:
            text, e = self.read(i) if self.per_item else (whole, err)
            result["read_error"] = result["read_error"] or e
            if text is None:
                result["unreadable"].append(i)
            elif i["key"] not in text:
                result["lost"].append(i)
            elif not present(i["value"], text):
                same_words = present(" ".join(i["value"].split()), " ".join(text.split()))
                result["tidied" if same_words else "changed"].append(i)
        return result


def present(value, text):
    """The value as printed plainly, or inside JSON with or without \\u escapes."""
    forms = {value, json.dumps(value)[1:-1], json.dumps(value, ensure_ascii=False)[1:-1]}
    forms |= {f.replace("\n", "\r\n") for f in forms}
    return any(f in text for f in forms)


class Items:
    def __init__(self):
        self.run, self.n = "p" + uuid.uuid4().hex[:6], 0

    def new(self, text="", label=""):
        self.n += 1
        key = f"{self.run}n{self.n}z"  # the closing z keeps n1 from matching inside n12
        return {"key": key, "value": f"{key} {text}" if text else key, "label": label, "ack": False}


# ------------------------------------------------------------------ attacks
def together(app, items, a):
    made = []
    with ThreadPoolExecutor(max_workers=a.writers) as ex:
        for _ in range(a.rounds):
            made += ex.map(app.save, [items.new() for _ in range(a.writers)])
    return made


def killed(app, items, a):
    def timed_save():
        t = time.perf_counter()
        made.append(app.save(items.new()))
        return time.perf_counter() - t

    made = []
    timed_save()
    normal = timed_save()
    for n in range(a.kills):
        item = items.new()
        p = app.start(item)
        try:  # spread the kills over the whole life of a normal save
            out, _ = p.communicate(timeout=normal * (n + 1) / (a.kills + 1))
            item["ack"] = app.acknowledged(p.returncode, out)  # it finished first
        except subprocess.TimeoutExpired:
            p.kill()
            p.communicate()
            item["killed"] = True  # never acknowledged: present or absent are both honest
        made.append(item)
        # The next save must still work and be kept. Its time sets the next kill: with one early measurement,
        # a computer that slows down gets every kill before the write starts, and nothing is tested.
        normal = timed_save()
    return made


def text(app, items, a):
    return [app.save(items.new(t, label)) for label, t in TEXTS.items()]


def damaged(app, items, a):
    made = [app.save(items.new()) for _ in range(3)]
    cut = a.file.read_bytes().rstrip()
    cut = cut[:-max(2, min(12, len(cut) // 4))]  # what a crash or full disk leaves behind
    a.file.write_bytes(cut)
    later = [app.save(items.new()) for _ in range(3)]
    now = a.file.read_bytes() if a.file.is_file() else b""
    # Judge the later saves, and the earlier items that survived the cut but that the app then wiped itself.
    return [i for i in made if i["ack"] and i["key"].encode() in cut and i["key"].encode() not in now] + later


ATTACKS = {"together": together, "killed": killed, "text": text, "damaged": damaged}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--save", required=True)
    ap.add_argument("--read", required=True)
    ap.add_argument("--ack")
    ap.add_argument("--file", type=Path)
    ap.add_argument("--writers", type=int, default=8)
    ap.add_argument("--rounds", type=int, default=5)
    ap.add_argument("--kills", type=int, default=12)
    ap.add_argument("--settle", type=float, default=0)
    ap.add_argument("--only", default="")
    ap.add_argument("--test-copy", action="store_true", help="required: you checked that this is not real data")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        if not a.test_copy:
            raise SetupError("this writes junk and kills saves; pass --test-copy once you know it cannot reach real data")
        names = [x for x in a.only.split(",") if x] or [n for n in ATTACKS if n != "damaged" or a.file]
        if set(names) - set(ATTACKS) or ("damaged" in names and not a.file):
            raise SetupError("--only takes together, killed, text, damaged (damaged also needs --file)")
        app, items = App(a.save, a.read, a.ack), Items()
        probe = app.save(items.new())
        if not probe["ack"]:
            raise SetupError("one plain save was not acknowledged: " + probe.get("out", "timed out").strip()[-300:])
        time.sleep(a.settle)
        r = app.check([probe])
        if r["lost"] or r["changed"]:
            raise SetupError("one plain save could not be read back" + (f": {r['read_error']}" if r["read_error"] else ""))
        if "damaged" in names and not a.file.is_file():
            raise SetupError(f"--file {a.file} is not a file")
        verdicts = []
        for name in sorted(names, key=list(ATTACKS).index):  # damaged goes last: it breaks the store
            made = ATTACKS[name](app, items, a)
            time.sleep(a.settle)
            r = app.check(made)
            n, bad = len(r["acked"]), sum(len(r[k]) for k in ("lost", "changed", "unreadable"))
            stopped = sum(bool(i.get("killed")) for i in made)
            # Refusing to touch a damaged file is honest; refusing every ordinary save tests nothing.
            word = "FAIL" if bad else "PASS" if n or name == "damaged" else "NOT PROVEN"
            verdicts.append(word)
            line = f"{word} {name}: {n} acknowledged"
            for kind in ("lost", "changed", "unreadable"):
                line += f", {len(r[kind])} {kind}"
            line += f", {len(r['refused']) - stopped} refused" + (f", {stopped} killed" if stopped else "")
            if n and not bad and name in ("together", "killed"):
                line += f" (0 of {n} still allows a true rate up to {100 * (1 - 0.05 ** (1 / n)):.0f}%)"
            print(line)
            for kind in ("lost", "changed", "unreadable", "tidied", "refused"):
                labels = [i["label"] or i["key"] for i in r[kind] if not i.get("killed")]
                if labels:
                    note = " (only spaces or line breaks differ)" if kind == "tidied" else ""
                    print(f"     {kind}{note}: {', '.join(labels[:8])}" + (f" and {len(labels) - 8} more" if len(labels) > 8 else ""))
            if r["read_error"]:
                print(f"     reading back failed: {r['read_error'].splitlines()[-1]}")
                break  # every later attack would only repeat this
        failed = "FAIL" in verdicts
        skipped = names[len(verdicts):] if len(verdicts) < len(names) else []
        print("RESULT: " + ("FAIL, the app said saved and it was not safe" if failed else
                            "NOT PROVEN, see above" if "NOT PROVEN" in verdicts else "PASS for the attacks above")
              + (f" ({len(skipped)} attack(s) not run)" if skipped else ""))
        if not failed and "NOT PROVEN" in verdicts:
            return 2
        return 1 if failed else 0
    except (SetupError, re.error) as e:
        print(f"setup error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
