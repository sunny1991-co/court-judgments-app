"""Start the next PDF backup run as soon as this one ends (owner, 02-01-2027: "raftaar badha do").

GitHub ran only 2-3 of the scheduled backup slots a day, while one run takes 5-15 minutes. A run that
went well asks for one more, up to MAX_PER_DAY dispatched runs of that workflow a UTC day. It stops
when a report shows nothing saved, failures above 1%, a full store, a source down or nothing pending.

  python -m pipeline.chain_next <run.log> <workflow file>
"""
import datetime as dt
import json
import os
import subprocess
import sys

MAX_PER_DAY = int(os.environ.get("CHAIN_MAX_PER_DAY", "24"))


def reports(text):
    out = []
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("{") and '"saved"' in line:
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
    return out


def worth_another(reps):
    """Why not to go on, or '' when every court's report says there is more to do and all went well."""
    if not reps:
        return "no report"
    for r in reps:
        name = r.get("court", r.get("store", "?"))
        if r.get("storage_full"):
            return f"{name}: store full"
        if r.get("sources_down"):
            return f"{name}: source down {r['sources_down']}"
        if r.get("failed", 0) > max(5, 0.01 * r.get("saved", 0)):
            return f"{name}: {r['failed']} failed"
        if r.get("pending") == 0:
            return f"{name}: nothing pending"
    if not any(r.get("saved", 0) > 0 for r in reps):
        return "nothing saved"
    return ""


def dispatched_today(runs, now):
    day = now.strftime("%Y-%m-%d")
    return sum(1 for r in runs if r.get("event") == "workflow_dispatch" and str(r.get("created_at", "")).startswith(day))


def main(log, workflow, gh=subprocess.run, now=None):
    now = now or dt.datetime.now(dt.timezone.utc)
    why = worth_another(reports(open(log, encoding="utf-8", errors="replace").read()))
    if why:
        print(f"no next run: {why}")
        return False
    repo = os.environ["GITHUB_REPOSITORY"]
    res = gh(["gh", "api", f"repos/{repo}/actions/workflows/{workflow}/runs?event=workflow_dispatch&per_page=100"],
             capture_output=True, text=True, check=True)
    n = dispatched_today(json.loads(res.stdout).get("workflow_runs", []), now)
    if n >= MAX_PER_DAY:
        print(f"no next run: {n} dispatched runs today already")
        return False
    gh(["gh", "workflow", "run", workflow, "--ref", "main", "--repo", repo], check=True)
    print(f"next run started ({n + 1} today)")
    return True


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
