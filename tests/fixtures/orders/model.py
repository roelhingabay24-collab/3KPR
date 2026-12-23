"""What should happen. DESIGN=stale models the mistake itself; APP picks the shop the real code uses."""
import os

from shop import Shop

STAFF = ("ann", "bob")
init = {"left": 100, "closed": False, "open": {}}


def actions(s):
    out = {}
    if not s["closed"]:
        out["close"] = {**s, "closed": True}
    for w in STAFF:
        if w not in s["open"]:
            if s["left"] >= 60 and not s["closed"]:
                out[f"{w} opens"] = {**s, "open": {**s["open"], w: s["left"]}}
        else:
            rest = {k: v for k, v in s["open"].items() if k != w}
            stale = os.environ.get("DESIGN") == "stale"
            pay = s["open"][w] >= 60 if stale else s["left"] >= 60 and not s["closed"]
            out[f"{w} refunds"] = {**s, "open": rest, "left": s["left"] - 60 if pay else s["left"]}
    return out


rules = {"never refund more than was paid": lambda s: s["left"] >= 0}


def done(s):
    return s["closed"] and not s["open"]


class Real:
    def __init__(self):
        self.shop = Shop(careful=os.environ.get("APP") != "careless")

    def do(self, event):
        if event == "close":
            if self.shop.row()[1]:
                raise Refused  # noqa: F821 - provided by orders.py
            return self.shop.close()
        who, verb = event.split()
        if verb == "opens":
            left, closed = self.shop.row()
            if who in self.shop.seen or left < 60 or closed:
                raise Refused  # noqa: F821
            return self.shop.open(who)
        if who not in self.shop.seen:
            raise Refused  # noqa: F821
        self.shop.refund(who)

    def state(self):
        left, closed = self.shop.row()
        return {"left": left, "closed": bool(closed), "open": dict(self.shop.seen)}

    def close(self):
        self.shop.db.close()
