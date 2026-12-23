"""Madhya Pradesh High Court: official judgments with neutral citations.

Source: the public JSON search endpoints of https://mphc.gov.in (no login,
no captcha), the same ones the court's own "Judgements" page calls:

  /search-citation-datewise?citation_date=YYYY-MM-DD&page=N
      every judgment given a neutral citation on that day (from 2020),
      with parties, advocates and the official PDF
  /judgements-afr-between-dates?branch=1&from_date=..&to_date=..
      judgments the court marked "Approved For Reporting" (from 2011)
  /datewise-judgement-search?from_date=..&to_date=..&page=N
      judgments with an official Hindi translation (PDF) and the judge

Only rows whose citation and PDF link pass strict checks are kept; a day
whose pages did not all load keeps its previous rows. Output, per year:
  mphc_cit_<year>.json.gz  {"cols": COLS, "rows": [...]}
  mphc_cit_state.json      which days/years were read, and when
  mphc_cit_index.json      counts per year for the app

Usage: python -m pipeline.mphc_citations <out_dir> [<previous_dir>]
"""
import datetime as dt
import gzip
import html
import json
import os
import re
import sys
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit, urlencode

BASE = "https://mphc.gov.in"
COLS = ["citation", "case", "date", "pet", "res", "pet_adv", "res_adv", "pdf", "hi_pdf", "afr", "judge"]
CITATION = re.compile(r"^(\d{4}):MPHC-(JBP|IND|GWL):(\d{1,7})$")
FIRST_CITATION_DAY = dt.date(2020, 1, 1)
FIRST_AFR_YEAR = 2011
RECENT_DAYS = 21          # always re-read: late uploads and corrections
HINDI_RECENT_MONTHS = 2
PAUSE = float(os.environ.get("MPHC_PAUSE", "0.4"))
BUDGET = float(os.environ.get("MPHC_SECONDS", str(40 * 60)))
UA = {"User-Agent": "Mozilla/5.0 (compatible; open-legal-archive)",
      "X-Requested-With": "XMLHttpRequest", "Accept": "application/json"}


def clean(s):
    s = html.unescape(str(s or "")).replace("\\'", "'").replace('\\"', '"')
    return re.sub(r"\s+", " ", s).strip()


def official_pdf(url):
    """The official PDF link, or "" when it is not a plain https mphc.gov.in PDF."""
    url = clean(url).replace(" ", "%20")
    try:
        p = urlsplit(url)
    except ValueError:
        return ""
    ok = (p.scheme == "https" and p.hostname == "mphc.gov.in" and p.port is None and not p.username
          and not p.query and not p.fragment and p.path.lower().endswith(".pdf") and "/../" not in p.path)
    return url if ok else ""


def iso(day):
    """'10-12-2026' or '10 Dec 2026' or '04-May-2026' -> '2026-12-10'; '' if invalid."""
    day = clean(day)
    for f in ("%d-%m-%Y", "%d %b %Y", "%d-%b-%Y", "%Y-%m-%d"):
        try:
            return dt.datetime.strptime(day, f).date().isoformat()
        except ValueError:
            pass
    return ""


def case_key(kind, no, year):
    kind, no, year = clean(kind).upper(), clean(no).lstrip("0"), clean(year)
    return f"{kind} {no}/{year}" if kind and no.isdigit() and re.fullmatch(r"\d{4}", year) else ""


def citation_row(r):
    """One record of search-citation-datewise -> row dict, or None if it fails a check."""
    cit = clean(r.get("citation_no"))
    m = CITATION.match(cit)
    day = iso(r.get("disp_dt")) or iso(r.get("order_date"))
    pdf = official_pdf(r.get("pdf_url"))
    case = case_key(r.get("case_type"), r.get("case_no_part"), r.get("case_year_part"))
    if not (m and day and pdf and case) or abs(int(m[1]) - int(day[:4])) > 1:
        return None
    return {"citation": cit, "case": case, "date": day, "pet": clean(r.get("pet_name")), "res": clean(r.get("res_name")),
            "pet_adv": clean(r.get("pet_adv")), "res_adv": clean(r.get("res_adv")), "pdf": pdf, "hi_pdf": "", "afr": 0, "judge": ""}


def afr_row(r):
    pdf, day = official_pdf(r.get("url")), iso(r.get("orderdate"))
    parts = clean(r.get("case_number")).split("/")
    case = case_key(*parts) if len(parts) == 3 else ""
    if not (pdf and day and case):
        return None
    return {"citation": "", "case": case, "date": day, "pet": clean(r.get("pet")), "res": clean(r.get("res")),
            "pet_adv": clean(r.get("pet_adv")), "res_adv": clean(r.get("res_adv")), "pdf": pdf, "hi_pdf": "", "afr": 1,
            "judge": clean(r.get("judge"))}


def same_doc(url):
    """PDF key that ignores the '_digi' (digitally signed) suffix and the storage/ prefix."""
    p = urlsplit(url).path.lower().replace("/storage/upload/", "/upload/")
    return re.sub(r"_digi(?=\.pdf$)", "", p)


class Archive:
    def __init__(self, rows=(), state=None):
        self.rows, self.docs, self.cases = {}, {}, {}
        self.state = state or {"days": {}, "afr_years": {}, "hindi_months": {}}
        for r in rows:
            self.put(r)

    @staticmethod
    def key(r):
        # one judgment can decide several connected cases: the court lists each case
        # separately under the same citation, so the case number is part of the key
        return r["citation"] + "|" + r["case"] if r["citation"] else "pdf:" + same_doc(r["pdf"])

    def put(self, r):
        k, doc = self.key(r), same_doc(r["pdf"])
        # an AFR-only row for the same PDF is replaced by its citation row
        twin = self.docs.get(doc)
        if twin and twin != k and twin.startswith("pdf:") and r["citation"]:
            old = self.rows.pop(twin)
            r["afr"], r["judge"], r["hi_pdf"] = max(r["afr"], old["afr"]), r["judge"] or old["judge"], r["hi_pdf"] or old["hi_pdf"]
        old = self.rows.get(k)
        if old:  # keep facts learnt from the other endpoints
            for f in ("hi_pdf", "judge"):
                r[f] = r[f] or old[f]
            r["afr"] = max(r["afr"], old["afr"])
        self.rows[k] = r
        self.docs[doc] = k
        self.cases[(r["case"], r["date"])] = k

    def mark_afr(self, a):
        k = self.docs.get(same_doc(a["pdf"])) or self.cases.get((a["case"], a["date"]))
        hit = self.rows.get(k) if k else None
        if hit:
            hit["afr"] = 1
            hit["judge"] = hit["judge"] or a["judge"]
        else:
            self.put(a)

    def add_hindi(self, eng_pdf, hi_pdf, judge):
        k = self.docs.get(same_doc(eng_pdf))
        if k:
            hit = self.rows[k]
            hit["hi_pdf"] = hi_pdf
            hit["judge"] = hit["judge"] or judge
            return True
        return False


class Source:
    def __init__(self, opener, pause=PAUSE):
        self.opener, self.pause, self.calls = opener, pause, 0

    def get(self, path, deadline=None, clock=time.monotonic, **params):
        """Fetch one API page without allowing retries to run past the collector budget."""
        def remaining():
            return None if deadline is None else deadline - clock()

        def check():
            left = remaining()
            if left is not None and left <= 0:
                raise TimeoutError("MPHC run time budget exhausted")
            return left

        left = check()
        pause = self.pause if left is None else min(self.pause, left)
        if pause > 0:
            time.sleep(pause)
        check()
        self.calls += 1
        url = BASE + path + "?" + urlencode(params)
        last = None
        for attempt in range(3):
            left = check()
            if left is not None and left < 0.05:
                raise TimeoutError("MPHC run time budget exhausted")
            timeout = 60 if left is None else min(60, left)
            try:
                with self.opener.open(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
                    data = json.loads(r.read(20_000_000))
                check()
                return data
            except Exception as e:  # network/JSON errors: retry only while budget remains
                last = e
                left = remaining()
                if left is not None and left <= 0:
                    raise TimeoutError("MPHC run time budget exhausted") from e
                if attempt < 2:
                    delay = 3 * (attempt + 1)
                    if left is not None:
                        if left <= delay:
                            if left > 0:
                                time.sleep(left)
                            raise TimeoutError("MPHC run time budget exhausted") from e
                    time.sleep(delay)
        raise RuntimeError(f"{url}: {last}")


def _check_deadline(deadline, clock):
    if deadline is not None and clock() >= deadline:
        raise TimeoutError("MPHC run time budget exhausted")


def read_day(src, day, deadline=None, clock=time.monotonic):
    """All rows for one day, or raise if any page fails (the day then keeps old rows)."""
    rows, page, total = [], 1, None
    while True:
        _check_deadline(deadline, clock)
        d = src.get("/search-citation-datewise", citation_date=day, page=page,
                    deadline=deadline, clock=clock)
        _check_deadline(deadline, clock)
        if not d.get("success", False):
            raise RuntimeError(f"{day}: success=false")
        meta = d.get("meta") or {}
        total = meta.get("total", total)
        rows += d.get("result") or []
        if not meta.get("has_more") or page >= int(meta.get("last_page") or page):
            break
        page += 1
        if page > 200:
            raise RuntimeError(f"{day}: too many pages")
    good = [x for x in map(citation_row, rows) if x]
    return good, int(total or 0), len(rows)


def read_hindi(src, first, last, deadline=None, clock=time.monotonic):
    out, page = [], 1
    while True:
        _check_deadline(deadline, clock)
        d = src.get("/datewise-judgement-search", from_date=first, to_date=last, page=page,
                    deadline=deadline, clock=clock)
        _check_deadline(deadline, clock)
        if not d.get("success", False):
            raise RuntimeError(f"hindi {first}: success=false")
        for r in d.get("data") or []:
            hi, en = official_pdf(r.get("pdf_url")), official_pdf(r.get("eng_pdf_url"))
            if hi and en and hi != en:
                out.append((en, hi, clean(r.get("judge_name"))))
        meta = d.get("meta") or {}
        if not meta.get("has_more"):
            return out
        page += 1
        if page > 400:
            raise RuntimeError("hindi: too many pages")


def plan_days(state, today, recent=RECENT_DAYS):
    """Recent days first, then the newest days never read completely, going back to 2020."""
    recent_days = [(today - dt.timedelta(days=i)).isoformat() for i in range(recent)]
    done = state.get("days", {})
    older, d = [], today - dt.timedelta(days=recent)
    while d >= FIRST_CITATION_DAY:
        s = d.isoformat()
        info = done.get(s)
        # complete = the whole listing was read, at least a week after that day. Rows that
        # fail the official-data check (no neutral citation / PDF / case) are dropped for
        # good; re-reading the day would not change them, so they do not make it incomplete.
        whole = info and (info.get("complete") or int(info.get("listed", 0)) >= int(info.get("total", 1)) > 0)
        if not (whole and info.get("checked", "") >= (d + dt.timedelta(days=7)).isoformat()):
            older.append(s)
        d -= dt.timedelta(days=1)
    return recent_days + older


def months_back(today, n):
    out, y, m = [], today.year, today.month
    for _ in range(n):
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    return out


def month_range(ym):
    y, m = map(int, ym.split("-"))
    first = dt.date(y, m, 1)
    last = (dt.date(y + (m == 12), m % 12 + 1, 1) - dt.timedelta(days=1))
    return first.isoformat(), last.isoformat()


def run(src, archive, today, budget=BUDGET, clock=time.monotonic):
    """Order: recent days, AFR this year, Hindi recent months, then the backfill
    (older days newest first, older AFR years, older Hindi months) while time lasts.
    The deadline is checked inside every paginated endpoint as well as between units."""
    start, st, log = clock(), archive.state, []
    deadline = start + budget
    st.setdefault("days", {}); st.setdefault("afr_years", {}); st.setdefault("hindi_months", {})
    now = today.isoformat()
    over = lambda: clock() >= deadline
    counts = {"days_read": 0, "rows_read": 0}

    def day(d):
        try:
            good, total, listed = read_day(src, d, deadline=deadline, clock=clock)
        except Exception as e:
            log.append(f"day {d}: {e}")
            return
        for r in good:
            archive.put(r)
        st["days"][d] = {"total": total, "got": len(good), "listed": listed, "checked": now,
                         "rejected": listed - len(good), "complete": listed >= total}
        counts["days_read"] += 1
        counts["rows_read"] += len(good)

    def afr(y):
        try:
            _check_deadline(deadline, clock)
            d = src.get("/judgements-afr-between-dates", branch=1, from_date=f"{y}-01-01",
                        to_date=f"{y}-12-31", deadline=deadline, clock=clock)
            _check_deadline(deadline, clock)
        except Exception as e:
            log.append(f"afr {y}: {e}")
            return
        got = [x for x in map(afr_row, d.get("data") or []) if x]
        for a in got:
            archive.mark_afr(a)
        st["afr_years"][str(y)] = {"rows": len(got), "checked": now}

    def hindi(ym):
        try:
            pairs = read_hindi(src, *month_range(ym), deadline=deadline, clock=clock)
        except Exception as e:
            log.append(f"hindi {ym}: {e}")
            return
        matched = sum(archive.add_hindi(*p) for p in pairs)
        st["hindi_months"][ym] = {"rows": len(pairs), "matched": matched, "checked": now}

    plan = plan_days(st, today)
    months = months_back(today, (today.year - 2019) * 12)
    steps = ([(day, d) for d in plan[:RECENT_DAYS]] + [(afr, today.year)] +
             [(hindi, m) for m in months[:HINDI_RECENT_MONTHS]] +
             [(day, d) for d in plan[RECENT_DAYS:]] +
             [(afr, y) for y in range(today.year - 1, FIRST_AFR_YEAR - 1, -1) if str(y) not in st["afr_years"]] +
             [(hindi, m) for m in months[HINDI_RECENT_MONTHS:] if m not in st["hindi_months"]])
    for fn, arg in steps:
        if over():
            break
        fn(arg)
    st["updated"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    return {**counts, "calls": src.calls, "errors": log[:20], "error_count": len(log), "rows_total": len(archive.rows)}


def load(prev):
    rows, state = [], None
    prev = Path(prev) if prev else None
    if prev and prev.is_dir():
        for f in sorted(prev.glob("mphc_cit_[0-9][0-9][0-9][0-9].json.gz")):
            d = json.load(gzip.open(f))
            if d.get("cols") != COLS:
                raise SystemExit(f"{f}: unexpected columns")
            rows += [dict(zip(COLS, r)) for r in d["rows"]]
        s = prev / "mphc_cit_state.json"
        if s.exists():
            state = json.loads(s.read_text())
    return Archive(rows, state)


def save(archive, out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    years = {}
    for r in archive.rows.values():
        y = r["date"][:4]
        years.setdefault(y, []).append(r)
        # The listing day can fall in the year after (or before) the citation's year,
        # e.g. 2025:MPHC-JBP:57875 listed on 2026-12-12. A copy in the citation's year
        # file lets a citation lookup open one file; reloading merges the copy (same key).
        cy = r["citation"][:4]
        if r["citation"] and cy != y:
            years.setdefault(cy, []).append(r)
    index = {"source": BASE + "/judgements", "cols": COLS, "years": {}, "updated": archive.state.get("updated")}
    for y, rows in sorted(years.items()):
        rows.sort(key=lambda r: (r["date"], r["citation"], r["pdf"]), reverse=True)
        data = json.dumps({"cols": COLS, "rows": [[r[c] for c in COLS] for r in rows]}, ensure_ascii=False,
                          separators=(",", ":")).encode()
        name = f"mphc_cit_{y}.json.gz"
        (out / name).write_bytes(gzip.compress(data, 9, mtime=0))
        index["years"][y] = {"file": name, "rows": len(rows), "citations": sum(1 for r in rows if r["citation"]),
                             "afr": sum(r["afr"] for r in rows), "hindi": sum(1 for r in rows if r["hi_pdf"]),
                             "copies": sum(1 for r in rows if r["date"][:4] != y)}
    days = archive.state.get("days", {})
    index["citation_days_read"] = len(days)
    index["oldest_day_read"] = min(days) if days else None
    (out / "mphc_cit_index.json").write_text(json.dumps(index, ensure_ascii=False, indent=1))
    (out / "mphc_cit_state.json").write_text(json.dumps(archive.state, ensure_ascii=False, separators=(",", ":")))
    return index


def opener():
    from pipeline.tls_repair import repaired_context
    ctx = repaired_context("mphc.gov.in")
    if ctx is None:
        import ssl
        ctx = ssl.create_default_context()  # the chain may have been fixed upstream
    return urllib.request.build_opener(urllib.request.HTTPSHandler(context=ctx))


def main(out, prev=None):
    archive = load(prev)
    before = len(archive.rows)
    report = run(Source(opener()), archive, dt.date.today())
    if report["days_read"] == 0 and before == 0:
        raise SystemExit("MPHC: nothing could be read; " + "; ".join(report["errors"][:3]))
    # The site answered nothing this run (e.g. 22-12-2026: every request timed out). The previous
    # files are kept as they are; the workflow shows the run as failed so the daily review sees it.
    report["source_down"] = report["days_read"] == 0 and report["error_count"] > 0
    index = save(archive, out)
    report["years"] = {y: v["rows"] for y, v in index["years"].items()}
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main(*sys.argv[1:])
