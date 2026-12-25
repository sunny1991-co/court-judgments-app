import re
import subprocess
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "pipeline" / "publish.sh"


def deletable(name):
    """Run the publish script's own case pattern on a name."""
    line = next(l for l in SCRIPT.read_text().splitlines() if "delete-asset" in l)
    pattern = re.search(r'case "\$a" in (\S+)\)', line).group(1)
    out = subprocess.run(["bash", "-c", f'a="$1"; case "$a" in {pattern}) echo yes ;; *) echo no ;; esac', "_", name],
                         capture_output=True, text=True, check=True).stdout.strip()
    return out == "yes"


def test_publish_prunes_only_its_own_court_files():
    assert deletable("hc_10_8_1960s_1.json.gz") and deletable("hc_23_23_2024_3.json.gz") and deletable("sc.json.gz")
    for other in ("hc_pdf_archive.json.gz", "hc_backup.json.gz", "mphc_cit_2026.json.gz", "ahc_afr.json.gz",
                  "rjhc_hindi.json.gz", "journal_pdf_archive.json", "manifest.json"):
        assert not deletable(other), other
