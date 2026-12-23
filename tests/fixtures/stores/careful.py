"""The same to-do list on SQLite: one transaction per save, honest errors."""
import json
import sqlite3
import sys

path, action = sys.argv[1], sys.argv[2]
db = sqlite3.connect(path, timeout=20)
with db:
    db.execute("CREATE TABLE IF NOT EXISTS items (text TEXT)")
    if action == "add":
        db.execute("INSERT INTO items VALUES (?)", (sys.argv[3],))
print(json.dumps([r[0] for r in db.execute("SELECT text FROM items")]) if action == "list" else "saved")
