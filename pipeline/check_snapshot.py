"""Fail closed before publishing a source snapshot with missing judgment coverage."""
import json
import sys
from pathlib import Path

def check(old, new):
    def coverage(m):
        rows = {("SC", "all"): int(m["sc"]["count"])}
        for court in m["hc"]:
            for shard in court["shards"]:
                rows[(court["code"], shard["label"])] = int(shard["count"])
        return rows
    before, after = coverage(old), coverage(new)
    drops = [(k, n, after.get(k, 0)) for k, n in before.items() if after.get(k, 0) < n]
    if drops:
        raise SystemExit("Judgment coverage decreased; manual review required: " + str(drops[:20]))
    old_bad = set(old.get("skipped_damaged_files", []))
    if set(new.get("skipped_damaged_files", [])) - old_bad:
        raise SystemExit("New unreadable source files; manual review required")
    if not new.get("updated_utc"):
        raise SystemExit("Missing snapshot timestamp")

if __name__ == "__main__":
    check(*(json.loads(Path(p).read_text()) for p in sys.argv[1:3]))
