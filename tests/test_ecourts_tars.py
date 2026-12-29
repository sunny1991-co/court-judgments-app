import io
import json
import tarfile

import pytest

from pipeline import ecourts_tars as T

FOLDER = T.ROOT + "data/tar/year=2026/court=8_9/bench=jaipur/"
URL = T.ROOT + "data/pdf/year=2026/court=8_9/bench=jaipur/"


def tar_of(files):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.PAX_FORMAT) as t:
        for name, raw in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(raw)
            t.addfile(info, io.BytesIO(raw))
    return buf.getvalue()


class Site:
    def __init__(self):
        a = {f"RJHC0{i}_1_2026-01-0{i}.pdf": b"%PDF-1.4 a" + str(i).encode() + b" %%EOF" for i in range(1, 4)}
        b = {"./RJHC09_1_2026-02-01.pdf": b"%PDF-1.4 b %%EOF", "../evil.pdf": b"x"}      # older parts: "./name"
        self.files = {FOLDER + "part-20260410T212152Z.tar": tar_of(a), FOLDER + "data.tar": tar_of(b),
                      FOLDER + "data.index.json": json.dumps({"parts": [
                          {"name": "part-20260410T212152Z.tar", "files": list(a)},
                          {"name": "data.tar", "files": ["RJHC09_1_2026-02-01.pdf", "RJHC08_1_2026-02-01.pdf"]},
                          {"name": "../x.tar", "files": ["RJHC05_1_2026-01-05.pdf"]}]}).encode()}
        self.calls = []

    def __call__(self, url, timeout=0):
        self.calls.append(url)
        return io.BytesIO(self.files[url])


def test_reads_pdfs_from_their_part_once(tmp_path):
    site = Site()
    src = T.TarSource(tmp_path, opener=site)
    assert src.get(URL + "RJHC02_1_2026-01-02.pdf") == b"%PDF-1.4 a2 %%EOF"
    assert src.get(URL + "RJHC03_1_2026-01-03.pdf") == b"%PDF-1.4 a3 %%EOF"
    assert src.get(URL + "RJHC09_1_2026-02-01.pdf") == b"%PDF-1.4 b %%EOF"         # older "data.tar" parts
    assert site.calls.count(FOLDER + "part-20260410T212152Z.tar") == 1 and site.calls.count(FOLDER + "data.index.json") == 1
    with pytest.raises(T.NotInTars):
        src.get(URL + "RJHC05_1_2026-01-05.pdf")
    with pytest.raises(T.NotInTars):
        src.get(URL + "RJHC08_1_2026-02-01.pdf")          # listed, but its part does not hold it          # only listed under a part name we refuse
    with pytest.raises(ValueError):
        src.get("https://example.com/data/pdf/year=2026/court=8_9/bench=jaipur/x.pdf")
    assert not list(tmp_path.rglob("evil.pdf")) and not list(tmp_path.rglob("*.tar"))


def test_keeps_few_parts_and_stops_at_its_budget(tmp_path):
    site = Site()
    src = T.TarSource(tmp_path, opener=site, keep=1)
    src.get(URL + "RJHC01_1_2026-01-01.pdf")
    src.get(URL + "RJHC09_1_2026-02-01.pdf")
    assert len([d for d in tmp_path.iterdir() if d.is_dir()]) == 1               # the first part was cleared
    small = T.TarSource(tmp_path / "b", opener=Site(), max_bytes=1)
    small.get(URL + "RJHC01_1_2026-01-01.pdf")
    with pytest.raises(OSError):
        small.get(URL + "RJHC09_1_2026-02-01.pdf")


def test_group_takes_a_parts_pdfs_together_and_keeps_other_links_in_place(tmp_path):
    src = T.TarSource(tmp_path, opener=Site())
    c = [(URL + "RJHC01_1_2026-01-01.pdf",), ("https://mphc.gov.in/a.pdf",), (URL + "RJHC09_1_2026-02-01.pdf",),
         (URL + "RJHC03_1_2026-01-03.pdf",), (URL + "RJHC77_1_2026-01-03.pdf",)]
    assert src.group(c) == [c[0], c[3], c[1], c[2], c[4]]
