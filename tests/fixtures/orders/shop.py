"""Refunds on a 100 order, in SQLite. Two staff each open the page, then press refund for 60."""
import sqlite3


class Shop:
    def __init__(self, careful):
        self.careful, self.seen = careful, {}
        self.db = sqlite3.connect(":memory:")
        self.db.execute("CREATE TABLE o (left_ INTEGER, closed INTEGER)")
        self.db.execute("INSERT INTO o VALUES (100, 0)")

    def row(self):
        return self.db.execute("SELECT left_, closed FROM o").fetchone()

    def open(self, who):
        self.seen[who] = self.row()[0]

    def refund(self, who):
        """The careless version trusts the amount shown when the page was opened, and forgets closed orders."""
        if self.careful:
            ok = self.db.execute("UPDATE o SET left_ = left_ - 60 WHERE left_ >= 60 AND closed = 0").rowcount
        else:
            ok = self.seen[who] >= 60
            if ok:
                self.db.execute("UPDATE o SET left_ = left_ - 60")
        del self.seen[who]
        return bool(ok)

    def close(self):
        self.db.execute("UPDATE o SET closed = 1")
