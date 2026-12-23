"""A to-do list with the usual mistakes: read-change-write without a lock, in place, errors read as empty."""
import json
import os
import sys
import time

path, action = sys.argv[1], sys.argv[2]
try:
    items = json.load(open(path))
except (OSError, ValueError):
    items = []
if action == "add":
    items.append(sys.argv[3][:100])
    with open(path, "w") as f:
        time.sleep(float(os.environ.get("STORE_PAUSE", 0)))  # a slow disk: the file is empty meanwhile
        json.dump(items, f)
print(json.dumps(items) if action == "list" else "saved")
