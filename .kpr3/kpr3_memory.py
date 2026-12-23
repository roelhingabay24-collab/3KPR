"""3KPR skill memory: what skills learn from use, governed by Approve / Improve / Reject / Pending.

    python kpr3_memory.py learn   <skill> "<one fact>" [--evidence "<how it was verified>"] [--source error|correction|test|research|success]
    python kpr3_memory.py confirm <skill> <id> --evidence "..."      assumption -> confirmed
    python kpr3_memory.py improve <skill> <id> "<better fact>" --evidence "..."
    python kpr3_memory.py reject  <skill> <id> --reason "..."
    python kpr3_memory.py revert  <skill> <seq>                      undo one logged change (rollback)
    python kpr3_memory.py recall  <skill> [query] [--k 5]           ranked, active entries only
    python kpr3_memory.py show    <skill> [--all]                   --all adds history and rejected proposals
    python kpr3_memory.py similar [skill]                           possible duplicates, for improve / reject
    python kpr3_memory.py stats

Store: $KPR3_HOME/memory/<skill>.jsonl (default ~/.kpr3), one append-only event log per skill,
shared by every platform. Nothing is ever overwritten: the current state is a fold over the log, so
every version, its evidence and every rejected proposal stay readable, and `revert` rolls back.

Rules (deterministic, no model call):
  - A fact with evidence is stored as confirmed; without evidence it is an assumption, never a fact.
  - A fact whose normalized terms equal an active entry's is refused as a duplicate (or, if it brings
    evidence for an assumption, confirms it). A merely similar fact (shared terms, matched exactly or
    by character trigrams) is stored and reported as a possible duplicate: a person or agent resolves
    it with improve / reject; nothing is merged or dropped automatically. A near-match with opposite
    polarity (not/never/avoid...) is a conflict: stored as pending, the existing entry is untouched.
  - Improve and confirm need evidence; reject needs a reason; confirmed entries are never replaced
    silently. Text, evidence or a reason that looks like a secret, or a fact longer than MAX_CHARS,
    is refused. A pending conflict is settled by rejecting one side, never by confirming both.
  - Each change runs under a per-skill file lock, so parallel sessions never lose or reuse an id.
Standard library only.
"""

import json
import math
import os
import re
import sys
import time
from contextlib import contextmanager
from functools import wraps
from pathlib import Path

MAX_CHARS = 300
SIMILAR = 0.6       # soft term overlap at or above which a fact is reported as a possible duplicate
TERM_MATCH = 0.6    # character-trigram Dice at or above which two terms count as the same word
NEAR = 0.5          # term-set similarity at or above which opposite polarity is a conflict
STATUS_RANK = {"confirmed": 0, "assumption": 1, "pending": 2}
NEGATIONS = {"not", "never", "no", "don't", "dont", "doesn't", "doesnt", "avoid", "without", "cannot",
             "can't", "cant", "isn't", "isnt", "aren't", "arent", "won't", "wont", "shouldn't", "fails"}
STOP = {"a", "an", "the", "is", "are", "be", "to", "of", "in", "on", "for", "and", "or", "it", "its", "this",
        "that", "with", "as", "by", "at", "use", "uses", "when", "if", "then", "so", "do", "does",
        "you", "your", "we", "our", "i", "my", "they", "their"}
SECRET = re.compile(r"(sk-[A-Za-z0-9_-]{16,}|AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{20,}|xox[abpr]-[A-Za-z0-9-]{10,}"
                    r"|-----BEGIN [A-Z ]*PRIVATE KEY|(?:password|passwd|secret|token|api[_-]?key)\s*[:=]\s*\S{6,}"
                    r")", re.I)
LONG_TOKEN = re.compile(r"[A-Za-z0-9+/]{40,}")
GIT_SHA = re.compile(r"[0-9a-f]{40}")
LOCK_WAIT = 5.0     # seconds to wait for another writer before giving up


def is_secret(*texts):
    """A known key format, or a long random-looking token. File paths (few digits) and full git
    commit hashes (exactly 40 hex characters) are ordinary evidence, not secrets."""
    for text in texts:
        text = str(text or "")
        if SECRET.search(text):
            return True
        for tok in LONG_TOKEN.findall(text):
            if sum(c.isdigit() for c in tok) >= 3 and not GIT_SHA.fullmatch(tok):
                return True
    return False


def _os_lock(f):
    """Try once to lock an open file; OSError if another process holds it. The OS releases the lock
    when the process ends, so a crash never leaves a stale lock behind."""
    if os.name == "nt":
        import msvcrt
        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)


def locked(method):
    """Run a change (read the state, decide, append) as one step per skill."""
    @wraps(method)
    def run(self, skill, *args, **kwargs):
        with self.lock(skill):
            return method(self, skill, *args, **kwargs)
    return run


def home():
    return Path(os.environ.get("KPR3_HOME") or Path.home() / ".kpr3")


def skill_key(name):
    """Plugin skills arrive as plugin:skill; the store keys on the skill's own name."""
    return re.sub(r"[^a-z0-9_.-]", "-", str(name).split(":")[-1].strip().lower())[:80] or "unnamed"


def words(text):
    return re.findall(r"[a-z0-9][a-z0-9'_.-]*", text.lower())


def stem(w):
    """Light suffix stripping so refund/refunds/refunded match; no dictionary, deterministic."""
    w = w.strip(".")
    for suf in ("ing", "ed", "es", "s"):
        if len(w) > len(suf) + 3 and w.endswith(suf):
            return w[: -len(suf)]
    return w


def terms(text):
    return {stem(w) for w in words(text) if w not in STOP and w not in NEGATIONS}


def negated(text):
    return bool(set(words(text)) & NEGATIONS)


def similarity(a, b):
    ta, tb = terms(a), terms(b)
    return len(ta & tb) / len(ta | tb) if ta and tb else 0.0


def _grams(w):
    w = f" {w} "
    return {w[i:i + 3] for i in range(len(w) - 2)}


def _same_word(a, b):
    """Equal, or (both 4+ chars) close in character trigrams: quote/quoted, deploy/deployment (not docs/documentation)."""
    if a == b:
        return True
    if min(len(a), len(b)) < 4:
        return False
    ga, gb = _grams(a), _grams(b)
    return 2 * len(ga & gb) / (len(ga) + len(gb)) >= TERM_MATCH


def overlap(a, b):
    """Share of the shorter fact's terms found in the other fact (exactly or by trigram match)."""
    ta, tb = terms(a), terms(b)
    if not ta or not tb:
        return 0.0
    small, big = (ta, tb) if len(ta) <= len(tb) else (tb, ta)
    return sum(1 for x in small if x in big or any(_same_word(x, y) for y in big)) / len(small)


def same_fact(a, b):
    """Deterministic duplicate: identical normalized terms and polarity. Only this is refused automatically."""
    return terms(a) == terms(b) and bool(terms(a)) and negated(a) == negated(b)


class Store:
    def __init__(self, root=None):
        self.root = Path(root) if root else home()
        self.dir = self.root / "memory"
        self._held = set()

    # --------------------------------------------------------------- log I/O
    def path(self, skill):
        return self.dir / f"{skill_key(skill)}.jsonl"

    @contextmanager
    def lock(self, skill):
        key = skill_key(skill)
        if key in self._held:  # learn() may call confirm()
            yield
            return
        self.dir.mkdir(parents=True, exist_ok=True)
        with (self.dir / f"{key}.lock").open("a+b") as f:
            deadline = time.monotonic() + LOCK_WAIT
            while True:
                try:
                    _os_lock(f)
                    break
                except OSError:
                    if time.monotonic() > deadline:
                        raise TimeoutError(f"memory for '{key}' is busy; nothing was written, try again")
                    time.sleep(0.02)
            self._held.add(key)
            try:
                yield
            finally:
                self._held.discard(key)
                if os.name == "nt":
                    import msvcrt
                    f.seek(0)
                    msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)

    def events(self, skill):
        p = self.path(skill)
        if not p.exists():
            return []
        out = []
        try:
            raw = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return []
        for line in raw.splitlines():
            try:
                ev = json.loads(line)
            except ValueError:
                continue  # a torn or corrupted line never breaks reading
            if isinstance(ev, dict):
                out.append(ev)
        return out

    def _append(self, skill, ev):
        self.dir.mkdir(parents=True, exist_ok=True)
        evs = self.events(skill)
        ev = {"seq": (max((e.get("seq", 0) for e in evs), default=0) + 1),
              "ts": time.strftime("%Y-%m-%dT%H:%M:%S"), **ev}
        p = self.path(skill)
        torn = p.exists() and p.stat().st_size and not p.read_bytes().endswith(b"\n")
        with p.open("a", encoding="utf-8") as f:  # after a torn line, start a new one or this event is lost too
            f.write(("\n" if torn else "") + json.dumps(ev, ensure_ascii=False) + "\n")  # one write per event
        return ev

    # ------------------------------------------------------------------ state
    def state(self, skill):
        evs = self.events(skill)
        reverted = {e.get("target") for e in evs if e.get("op") == "revert"}
        entries, rejected = {}, []
        for e in evs:
            if e.get("seq") in reverted or e.get("op") == "revert":
                continue
            op = e.get("op")
            if op in ("add", "improve"):
                if not (str(e.get("id", "")).isdigit() and isinstance(e.get("text"), str)
                        and e.get("status") in STATUS_RANK):
                    continue  # a valid-JSON but malformed entry is skipped, not fatal
                entries[e["id"]] = {"id": e["id"], "text": e["text"], "status": e["status"],
                                    "evidence": e.get("evidence"), "source": e.get("source"),
                                    "conflicts": e.get("conflicts"), "similar_to": e.get("similar_to"),
                                    "since": e.get("ts"), "active": True}
                if op == "improve" and e.get("supersedes") in entries:
                    entries[e["supersedes"]]["active"] = False
                    entries[e["supersedes"]]["superseded_by"] = e["id"]
            elif op == "confirm" and e.get("id") in entries:
                entries[e["id"]].update(status="confirmed", evidence=e.get("evidence"))
            elif op == "reject" and e.get("id") in entries:
                entries[e["id"]].update(active=False, rejected=e.get("reason"))
            elif op == "refused":
                rejected.append(e)
        return entries, rejected

    def active(self, skill):
        return [x for x in self.state(skill)[0].values() if x["active"]]

    def _next_id(self, skill):
        ids = [int(e["id"]) for e in self.events(skill) if str(e.get("id", "")).isdigit()]
        return str(max(ids, default=0) + 1)

    # -------------------------------------------------------------- governance
    def _refuse(self, skill, text, reason, **extra):
        self._append(skill, {"op": "refused", "text": text, "reason": reason, **extra})
        return {"outcome": "reject", "reason": reason, **extra}

    def _open_conflict(self, entries, x):
        """The active entry a pending one contradicts (following improvements), or None."""
        c = entries.get(x.get("conflicts")) if x["status"] == "pending" else None
        while c and not c["active"]:
            c = entries.get(c.get("superseded_by"))
        return c

    def _conflict_refusal(self, x, c):
        return {"outcome": "reject", "conflicts": c["id"],
                "reason": f"[{x['id']}] contradicts [{c['id']}], which is still active; reject the wrong one first"}

    @locked
    def learn(self, skill, text, evidence=None, source=None, status=None):
        text = " ".join(str(text).split())
        evidence = " ".join(str(evidence).split()) if evidence else None
        if not text:
            return {"outcome": "reject", "reason": "empty fact"}
        if is_secret(text, evidence, source):
            return {"outcome": "reject", "reason": "looks like a secret; not stored"}  # never logged
        if len(text) > MAX_CHARS:
            return self._refuse(skill, text[:MAX_CHARS], f"longer than {MAX_CHARS} characters; state one fact")
        current = self.active(skill)
        for x in current:
            if same_fact(text, x["text"]):
                if x["status"] == "assumption" and evidence:
                    return self.confirm(skill, x["id"], evidence)
                return self._refuse(skill, text, f"duplicate of [{x['id']}]", duplicate_of=x["id"])
        similar = []
        for x in current:
            if negated(text) != negated(x["text"]):
                if similarity(text, x["text"]) >= NEAR:
                    ev = self._append(skill, {"op": "add", "id": self._next_id(skill), "text": text,
                                              "status": "pending", "evidence": evidence, "source": source,
                                              "conflicts": x["id"]})
                    return {"outcome": "pending", "id": ev["id"],
                            "reason": f"contradicts [{x['id']}]; kept for a decision"}
            elif x["status"] != "pending" and overlap(text, x["text"]) >= SIMILAR:
                similar.append(x["id"])
        if status == "pending":
            st = "pending"
        else:
            st = "confirmed" if evidence else "assumption"
        ev = self._append(skill, {"op": "add", "id": self._next_id(skill), "text": text, "status": st,
                                  "evidence": evidence, "source": source,
                                  **({"similar_to": similar} if similar else {})})
        out = {"outcome": "approve", "id": ev["id"], "status": st}
        if similar:  # stored, not merged: the decision stays with a person or agent
            out["possible_duplicates"] = similar
            out["note"] = (f"possible duplicate of {', '.join('[' + i + ']' for i in similar)}: if it restates one, "
                           f"reject one of them (reject <skill> <id> --reason ...) or improve it into one fact")
        elif not (evidence or status in (None, "assumption", "pending")):
            out["note"] = "no evidence: stored as assumption"
        return out

    @locked
    def confirm(self, skill, id_, evidence):
        entries, _ = self.state(skill)
        x = entries.get(str(id_))
        if not x or not x["active"]:
            return {"outcome": "reject", "reason": f"no active entry [{id_}]"}
        if not evidence:
            return self._refuse(skill, x["text"], "confirm needs evidence", target=x["id"])
        if is_secret(evidence):
            return {"outcome": "reject", "reason": "looks like a secret; not stored"}
        if c := self._open_conflict(entries, x):
            return self._conflict_refusal(x, c)
        self._append(skill, {"op": "confirm", "id": x["id"], "evidence": " ".join(str(evidence).split())})
        return {"outcome": "improve", "id": x["id"], "status": "confirmed"}

    @locked
    def improve(self, skill, id_, text, evidence):
        entries, _ = self.state(skill)
        x = entries.get(str(id_))
        text = " ".join(str(text).split())
        if not x or not x["active"]:
            return {"outcome": "reject", "reason": f"no active entry [{id_}]"}
        if is_secret(text, evidence):
            return {"outcome": "reject", "reason": "looks like a secret; not stored"}
        if not evidence:
            return self._refuse(skill, text, "improve needs evidence that the new form is better", target=x["id"])
        if c := self._open_conflict(entries, x):
            return self._conflict_refusal(x, c)
        if len(text) > MAX_CHARS:
            return self._refuse(skill, text[:MAX_CHARS], f"longer than {MAX_CHARS} characters", target=x["id"])
        for y in entries.values():
            if y["active"] and y["id"] != x["id"] and same_fact(text, y["text"]):
                return self._refuse(skill, text, f"duplicate of [{y['id']}]; reject [{x['id']}] instead",
                                    target=x["id"], duplicate_of=y["id"])
        ev = self._append(skill, {"op": "improve", "id": self._next_id(skill), "supersedes": x["id"],
                                  "text": text, "status": "confirmed",
                                  "evidence": " ".join(str(evidence).split())})
        return {"outcome": "improve", "id": ev["id"], "supersedes": x["id"]}

    @locked
    def reject(self, skill, id_, reason):
        entries, _ = self.state(skill)
        x = entries.get(str(id_))
        if not x or not x["active"]:
            return {"outcome": "reject", "reason": f"no active entry [{id_}]"}
        if not reason:
            return {"outcome": "reject", "reason": "reject needs a reason"}
        if is_secret(reason):
            return {"outcome": "reject", "reason": "looks like a secret; nothing was changed"}
        self._append(skill, {"op": "reject", "id": x["id"], "reason": " ".join(str(reason).split())})
        return {"outcome": "reject", "id": x["id"]}

    @locked
    def revert(self, skill, seq):
        evs = {e.get("seq"): e for e in self.events(skill)}
        if int(seq) not in evs or evs[int(seq)].get("op") in ("revert", "refused"):
            return {"outcome": "reject", "reason": f"no revertible change #{seq}"}
        self._append(skill, {"op": "revert", "target": int(seq)})
        return {"outcome": "improve", "reverted": int(seq)}

    # --------------------------------------------------------------- retrieval
    def recall(self, skill, query="", k=5):
        items = self.active(skill)
        q = terms(query)
        if q:
            n = len(items) or 1
            df = {t: sum(t in terms(x["text"]) for x in items) for t in q}
            def score(x):
                tx = terms(x["text"])
                return sum(math.log(1 + n / df[t]) for t in q if t in tx and df[t])
            items = [x for x in items if score(x) > 0]
            items.sort(key=lambda x: (-score(x), STATUS_RANK[x["status"]], -int(x["id"])))
        else:
            items.sort(key=lambda x: (STATUS_RANK[x["status"]], -int(x["id"])))
        return items[:k]

    def render(self, skill, budget_chars=1200):
        """Context for a skill load: confirmed first, then assumptions; pending only counted."""
        items = [x for x in self.recall(skill, k=50) if x["status"] != "pending"]
        pending = sum(1 for x in self.active(skill) if x["status"] == "pending")
        lines, used = [], 0
        for x in items:
            mark = "" if x["status"] == "confirmed" else " (assumption, unverified)"
            line = f"- [{x['id']}]{mark} {x['text']}"
            if used + len(line) > budget_chars:
                break
            lines.append(line)
            used += len(line)
        extra = len(items) - len(lines)
        if not lines and not pending:
            return None
        head = f"3KPR memory for skill '{skill_key(skill)}' (confirmed unless marked):"
        tail = []
        if extra:
            tail.append(f"{extra} more: recall with a query.")
        if pending:
            tail.append(f"{pending} pending conflict(s): see `show`.")
        return "\n".join([head, *lines, *([" ".join(tail)] if tail else [])])

    def similar(self, skill):
        """Possible duplicates among active, non-pending entries, most similar first. Report only."""
        items = [x for x in self.active(skill) if x["status"] != "pending"]
        out = []
        for i, a in enumerate(items):
            for b in items[i + 1:]:
                if negated(a["text"]) == negated(b["text"]):
                    score = overlap(a["text"], b["text"])
                    if score >= SIMILAR:
                        out.append({"ids": [a["id"], b["id"]], "score": round(score, 2),
                                    "texts": [a["text"], b["text"]]})
        return sorted(out, key=lambda r: -r["score"])

    def skills(self, with_memory=False):
        """Skills that have a log; with_memory: only those with at least one active entry."""
        names = sorted(p.stem for p in self.dir.glob("*.jsonl")) if self.dir.exists() else []
        return [n for n in names if self.active(n)] if with_memory else names


def cli_hint(skill=None):
    me = Path(__file__).resolve().as_posix()
    name = skill_key(skill) if skill else "<skill>"
    return (f'If a skill run proves a reusable fact (an error and its fix, a user correction, a test result), '
            f'record it: python "{me}" learn {name} "<fact>" --evidence "<how verified>"')


def main(argv):
    import argparse
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # facts may hold any character; the Windows default is cp1252
    ap = argparse.ArgumentParser(prog="kpr3_memory")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("learn"); p.add_argument("skill"); p.add_argument("text")
    p.add_argument("--evidence"); p.add_argument("--source"); p.add_argument("--status", choices=["assumption", "pending"])
    p = sub.add_parser("confirm"); p.add_argument("skill"); p.add_argument("id"); p.add_argument("--evidence", required=True)
    p = sub.add_parser("improve"); p.add_argument("skill"); p.add_argument("id"); p.add_argument("text")
    p.add_argument("--evidence", required=True)
    p = sub.add_parser("reject"); p.add_argument("skill"); p.add_argument("id"); p.add_argument("--reason", required=True)
    p = sub.add_parser("revert"); p.add_argument("skill"); p.add_argument("seq", type=int)
    p = sub.add_parser("recall"); p.add_argument("skill"); p.add_argument("query", nargs="?", default="")
    p.add_argument("--k", type=int, default=5)
    p = sub.add_parser("show"); p.add_argument("skill"); p.add_argument("--all", action="store_true")
    p = sub.add_parser("similar"); p.add_argument("skill", nargs="?")
    sub.add_parser("stats")
    a = ap.parse_args(argv)
    s = Store()
    if a.cmd == "learn":
        r = s.learn(a.skill, a.text, a.evidence, a.source, a.status)
    elif a.cmd == "confirm":
        r = s.confirm(a.skill, a.id, a.evidence)
    elif a.cmd == "improve":
        r = s.improve(a.skill, a.id, a.text, a.evidence)
    elif a.cmd == "reject":
        r = s.reject(a.skill, a.id, a.reason)
    elif a.cmd == "revert":
        r = s.revert(a.skill, a.seq)
    elif a.cmd == "recall":
        r = s.recall(a.skill, a.query, a.k)
    elif a.cmd == "show":
        entries, refused = s.state(a.skill)
        r = list(entries.values()) if a.all else s.active(a.skill)
        if a.all:
            r = {"entries": r, "refused": refused, "log": str(s.path(a.skill))}
    elif a.cmd == "similar":
        names = [skill_key(a.skill)] if a.skill else s.skills()
        r = {k: found for k in names if (found := s.similar(k))}
    else:
        r = {}
        for k in s.skills():
            act = s.active(k)
            r[k] = {"active": len(act), "pending": sum(x["status"] == "pending" for x in act),
                    "possible_duplicates": len(s.similar(k)), "events": len(s.events(k))}
    print(json.dumps(r, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except TimeoutError as e:  # another session held the lock for LOCK_WAIT seconds
        sys.exit(f"error: {e}")
