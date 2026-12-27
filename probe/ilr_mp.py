import json, os, subprocess
os.environ["MP_LEGAL_VERIFY"] = "80"
from pipeline import mp_legal_catalogue as M
subprocess.run("gh release download mp-legal-data -p mp_legal.json -D prev || true", shell=True)
M.main("out", "prev/mp_legal.json")
d = json.load(open("out/mp_legal.json"))
for x in d["documents"]:
    if x.get("source") == "ilr": print("ILR", x["status"], x.get("bytes"), x["title"], x["url"])
print("FAIL", d.get("failures"))
