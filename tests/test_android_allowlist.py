"""Compile MainActivity.allowed() on its own and check the data-URL allowlist.

The Android app fetches data only from its own release, its Cloudflare mirror and the public judgment
buckets. A bare prefix match would also accept dot segments that a server normalises into another path.
"""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "android/app/src/main/java/in/courtjudgments/app/MainActivity.java"
R = "https://github.com/sunny1991-co/court-judgments-app/releases/download/"
CASES = [
    (R + "data-latest/sc.json.gz", True),
    (R + "law-pdfs-f2/law-f25d61547212f152dda8c96b19ac05a286f3a9eb6a95490ab55ec40aa4f53197.pdf", True),
    ("https://kaagazkit-faisla.pages.dev/hc_10_8_2023_1.json.gz", True),
    ("https://kaagazkit-faisla.pages.dev/manifest.json?t=1", True),
    ("https://kaagazkit.pages.dev/manifest.json?t=1", True),
    ("https://kaagazkit.pages.dev.evil.com/x", False),
    ("https://indian-supreme-court-judgments.s3.ap-south-1.amazonaws.com/data/pdf/year=2014/english/2014_8_128_143_EN.pdf", True),
    (R + "../../../../evil/repo/releases/download/t/x", False),
    (R + "%2e%2e/%2e%2e/%2e%2e/%2e%2e/evil/repo/x", False),
    (R + "./x", False),
    ("https://kaagazkit-faisla.pages.dev:8443/x", False),
    ("http://kaagazkit-faisla.pages.dev/x", False),
    ("https://kaagazkit-faisla.pages.dev.evil.com/x", False),
    ("https://kaagazkit-faisla.pages.dev/x#frag", False),
    ("not a url", False),
    ("https://mphc.gov.in/storage/upload/jabalpur/MPHCJB/2011/WP/3891/WP_3891_2011_FinalOrder_10-12-2026_digi.pdf", True),
    ("https://mphc.gov.in/order_translated/1/2026/CRR/850/CRR_850_2026_Order_04-May-2026.pdf", True),
    ("https://mphc.gov.in/upload/indore/MPHCIND/2025/WP/14860/WP_14860_2025_FinalOrder_05-05-2025_digi.pdf", True),
    ("https://hcraj.nic.in/rhcjodh240618/orders/2024/206800117872024_6_H.pdf", True),
    ("https://hcraj.nic.in/jaipur/orders/2020/207600006822020_4_H.pdf", True),
    ("https://hcraj.nic.in/cishcraj-jp/citation", False),
    ("https://hcraj.nic.in/jaipur/orders/../../hcraj/x.pdf", False),
    ("https://hcraj.nic.in.evil.com/jaipur/orders/x.pdf", False),
    ("https://mphc.gov.in/judgements", False),
    ("https://mphc.gov.in/storage/upload/../../login", False),
    ("https://mphc.gov.in.evil.com/storage/upload/x.pdf", False),
]


@pytest.mark.skipif(not shutil.which("javac"), reason="needs a JDK")
def test_allowed_rejects_traversal_and_keeps_real_sources(tmp_path):
    src = SRC.read_text()
    allow = re.search(r"private static final String\[\] ALLOWED = \{.*?\};", src, re.S).group(0)
    meth = re.search(r"    static boolean allowed\(String url\) \{.*?\n    \}", src, re.S).group(0)
    calls = "".join(f'System.out.println(allowed("{u}"));\n' for u, _ in CASES)
    (tmp_path / "T.java").write_text("public class T {\n" + allow + "\n" + meth +
                                     "\npublic static void main(String[] a){\n" + calls + "System.out.println(allowed(null));}}\n")
    subprocess.run(["javac", "T.java"], cwd=tmp_path, check=True, capture_output=True)
    out = subprocess.run(["java", "-cp", str(tmp_path), "T"], check=True, capture_output=True, text=True).stdout.split()
    assert out == [str(w).lower() for _, w in CASES] + ["false"]
