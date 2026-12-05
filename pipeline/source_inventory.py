"""Fingerprint the published parquet source inventories without downloading records."""
import hashlib
import json
import subprocess
import sys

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

def live_fingerprint():
    inventories = {}
    for bucket in BUCKETS:
        raw = subprocess.check_output(["aws", "s3api", "list-objects-v2", "--bucket", bucket,
            "--prefix", "metadata/parquet/", "--no-sign-request", "--region", "ap-south-1", "--output", "json"], text=True)
        inventories[bucket] = json.loads(raw).get("Contents", [])
    return fingerprint(inventories)

if __name__ == "__main__":
    print(live_fingerprint())
