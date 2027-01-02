import datetime as dt
import json

from pipeline import chain_next as C

NOW = dt.datetime(2027, 1, 2, 18, 0, tzinfo=dt.timezone.utc)
RJ = {"store": "github-releases", "court": "rj", "saved": 6000, "failed": 0, "storage_full": False, "sources_down": []}


def test_only_good_runs_with_work_left_go_on():
    ok = C.worth_another
    assert ok([RJ, dict(RJ, court="up")]) == ""
    assert ok([]) == "no report"
    assert "store full" in ok([dict(RJ, storage_full=True)])
    assert "source down" in ok([dict(RJ, sources_down=["ecourts"])])
    assert "61 failed" in ok([dict(RJ, failed=61)]) and ok([dict(RJ, failed=5)]) == ""
    assert "nothing pending" in ok([dict(RJ, pending=0)])
    assert ok([dict(RJ, saved=0), dict(RJ, court="up", saved=0)]) == "nothing saved"
    assert ok([dict(RJ, saved=0), dict(RJ, court="up")]) == ""      # RJ done, UP still going


def test_reports_are_read_from_the_log_lines():
    log = "MuPDF warning\n" + json.dumps(RJ) + "\n{not json\n"
    assert C.reports(log) == [RJ]


def run(tmp_path, reps, runs):
    log = tmp_path / "run.log"
    log.write_text("\n".join(json.dumps(r) for r in reps))
    calls = []

    class Res:
        stdout = json.dumps({"workflow_runs": runs})

    def gh(args, **kw):
        calls.append(args)
        return Res()
    return C.main(str(log), "gh-state-backup.yml", gh=gh, now=NOW), calls


def test_dispatches_at_most_max_per_day(tmp_path, monkeypatch):
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    today = [{"event": "workflow_dispatch", "created_at": "2027-01-02T10:00:00Z"}] * (C.MAX_PER_DAY - 1)
    old = [{"event": "workflow_dispatch", "created_at": "2027-01-01T10:00:00Z"}] * 50
    started, calls = run(tmp_path, [RJ], today + old + [{"event": "schedule", "created_at": "2027-01-02T01:00:00Z"}])
    assert started and calls[-1][:3] == ["gh", "workflow", "run"] and "gh-state-backup.yml" in calls[-1]
    started, calls = run(tmp_path, [RJ], today + today[:1])
    assert not started and len(calls) == 1
    started, calls = run(tmp_path, [dict(RJ, failed=500)], [])
    assert not started and calls == []


def test_workflows_chain_and_lookup_skips_chained_runs():
    for f in ("gh-state-backup.yml", "gh-mp-backup.yml"):
        s = open(f".github/workflows/{f}").read()
        assert f"pipeline.chain_next run.log {f}" in s and "actions: write" in s
    assert "workflow_run.event != 'workflow_dispatch'" in open(".github/workflows/pdf-lookup.yml").read()
