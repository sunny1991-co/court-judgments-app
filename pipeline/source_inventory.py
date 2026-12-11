"""Fingerprint the published parquet source inventories without downloading records."""
import hashlib
import json
import subprocess
import sys
import re

BUCKETS = ("indian-supreme-court-judgments", "indian-high-court-judgments")

def fingerprint(inventories):
    records = []
    for bucket in BUCKETS:
        entries = [x for x in inventories[bucket] if x["Key"].endswith(".parquet")]
        if not entries:
            raise ValueError("Empty parquet inventory: " + bucket)
        for x in entries:
            records.append([bucket, x["Key"], x["ETag"], x["Size"], x["LastModified"]])
    records.sort()
    return hashlib.sha256(json.dumps(records, separators=(",", ":")).encode()).hexdigest()

def live_inventory():
    inventories = {}
    for bucket in BUCKETS:
        raw = subprocess.check_output(["aws", "s3api", "list-objects-v2", "--bucket", bucket,
            "--prefix", "metadata/parquet/", "--no-sign-request", "--region", "ap-south-1", "--output", "json"], text=True)
        inventories[bucket] = json.loads(raw).get("Contents", [])
    fingerprint(inventories)  # reject missing / empty buckets
    return inventories

def live_fingerprint():
    return fingerprint(live_inventory())

def groups(inventories):
    """Return exact object inventory by SC or HC court, including object identity."""
    result = {"sc": []}
    for bucket in BUCKETS:
        for x in inventories[bucket]:
            key = x["Key"]
            if not key.endswith(".parquet"):
                continue
            if bucket == BUCKETS[0]:
                group = "sc"
            else:
                m = re.search(r"court=([0-9]+_[0-9]+)/", key)
                if not m:
                    raise ValueError("Unexpected HC parquet path: " + key)
                group = m.group(1)
            result.setdefault(group, []).append((bucket, key, x["ETag"], x["Size"], x["LastModified"]))
    return {k: sorted(v) for k, v in result.items()}

def changed_groups(before, after):
    a, b = groups(before), groups(after)
    return {k for k in a.keys() | b.keys() if a.get(k) != b.get(k)}

if __name__ == "__main__":
    print(live_fingerprint())
