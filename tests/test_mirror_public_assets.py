import hashlib
from pathlib import Path

from pipeline.mirror_public_assets import CURL_RETRY_ARGS, download, valid


def test_asset_integrity(tmp_path):
    f = tmp_path / "manifest.json"
    raw = b'{"rows":8}'
    f.write_bytes(raw)
    digest = "sha256:" + hashlib.sha256(raw).hexdigest()
    assert valid(f, len(raw), digest)
    assert not valid(f, len(raw) + 1, digest)
    assert not valid(f, len(raw), "sha256:" + "0" * 64)
    assert not valid(tmp_path / "missing", len(raw), digest)


def test_download_uses_longer_transient_retry_window(monkeypatch, tmp_path):
    raw = b'{"rows":8}'
    digest = "sha256:" + hashlib.sha256(raw).hexdigest()
    commands = []

    def fake_run(command, check):
        commands.append(command)
        output = Path(command[command.index("--output") + 1])
        output.write_bytes(raw)

    monkeypatch.setattr("pipeline.mirror_public_assets.subprocess.run", fake_run)
    download(
        tmp_path,
        (
            "manifest.json",
            ("https://github.com/example/repo/releases/download/data-latest/manifest.json",
             len(raw), digest, 123),
        ),
    )

    assert valid(tmp_path / "manifest.json", len(raw), digest)
    assert len(commands) == 1
    command = commands[0]
    for option, expected in (
        ("--retry", "5"),
        ("--retry-delay", "10"),
        ("--retry-max-time", "300"),
        ("--max-time", "180"),
    ):
        assert command[command.index(option) + 1] == expected
    assert CURL_RETRY_ARGS == [
        "--retry", "5", "--retry-delay", "10",
        "--retry-max-time", "300", "--max-time", "180",
    ]
