"""Temporary probe (branch only): run the Rajasthan HC Hindi collector once and show what it read."""
import gzip, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline import rjhc_hindi as rj

rep = rj.main("probe_out")
d = json.loads(gzip.decompress(Path("probe_out", rj.FILE).read_bytes()))
print("SIZE", Path("probe_out", rj.FILE).stat().st_size)
for r in d["rows"][:5] + d["rows"][-3:]:
    print("ROW", r)
years = {}
for r in d["rows"]:
    years[r[3][:4]] = years.get(r[3][:4], 0) + 1
print("YEARS", sorted(years.items()))
import base64
raw = Path("probe_out", rj.FILE).read_bytes()
for i in range(0, len(raw), 3000):
    print("B64", base64.b64encode(raw[i:i + 3000]).decode())
