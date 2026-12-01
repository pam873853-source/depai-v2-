"""Unit test keamanan: ZIP Slip, zip bomb, symlink, path traversal, command policy, SSRF, enkripsi."""
import io
import os
import stat
import zipfile
from pathlib import Path

import pytest

from app.core.errors import DepaiError
from app.security.archives import create_zip, extract_zip
from app.security.command_policy import classify
from app.security.crypto import decrypt_secret, encrypt_secret, key_hint
from app.security.netguard import check_url
from app.security.paths import safe_join


def _zip(tmp: Path, entries: dict, name="t.zip") -> Path:
    p = tmp / name
    with zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as z:
        for n, data in entries.items():
            if isinstance(data, zipfile.ZipInfo):
                z.writestr(data, "target")
            else:
                z.writestr(n, data)
    return p


def test_zip_slip_rejected(tmp_path):
    p = _zip(tmp_path, {"../../evil.txt": "x"})
    with pytest.raises(DepaiError, match="ZIP Slip"):
        extract_zip(p, tmp_path / "out")
    assert not (tmp_path.parent / "evil.txt").exists()


def test_absolute_path_rejected(tmp_path):
    p = _zip(tmp_path, {"/etc/evil": "x"})
    with pytest.raises(DepaiError, match="absolut"):
        extract_zip(p, tmp_path / "out")


def test_zip_bomb_ratio(tmp_path, monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "max_compression_ratio", 50)
    p = _zip(tmp_path, {"big.txt": "0" * (12 * 1024 * 1024)})
    with pytest.raises(DepaiError, match="zip bomb"):
        extract_zip(p, tmp_path / "out")


def test_extract_size_limit(tmp_path, monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "max_extract_mb", 1)
    p = _zip(tmp_path, {"a.txt": os.urandom(2 * 1024 * 1024).hex()[:2 * 1024 * 1024]})
    with pytest.raises(DepaiError, match="batas"):
        extract_zip(p, tmp_path / "out")


def test_symlink_and_executables_skipped_root_flattened(tmp_path):
    link = zipfile.ZipInfo("proj/link")
    link.external_attr = (stat.S_IFLNK | 0o777) << 16
    p = _zip(tmp_path, {"proj/index.html": "<h1>x</h1>", "proj/link": link, "proj/bad.exe": "MZ",
                        "proj/node_modules/x.js": "1", "__MACOSX/._a": "x"})
    rep = extract_zip(p, tmp_path / "out")
    assert rep.files == ["index.html"]
    assert rep.root_stripped == "proj"
    reasons = {s["reason"] for s in rep.skipped}
    assert any("symlink" in r for r in reasons) and any("executable" in r for r in reasons)
    assert (tmp_path / "out" / "index.html").read_text() == "<h1>x</h1>"


def test_create_zip_roundtrip(tmp_path):
    src = tmp_path / "src"
    (src / "a").mkdir(parents=True)
    (src / "a" / "f.txt").write_text("hi")
    (src / "node_modules").mkdir()
    (src / "node_modules" / "x").write_text("skip")
    n = create_zip(src, tmp_path / "o.zip")
    assert n == 1
    assert zipfile.ZipFile(tmp_path / "o.zip").namelist() == ["a/f.txt"]


def test_safe_join_traversal(tmp_path):
    with pytest.raises(DepaiError):
        safe_join(tmp_path, "../etc/passwd")
    assert safe_join(tmp_path, "a/b.txt") == (tmp_path / "a" / "b.txt").resolve()
    os.symlink("/etc", tmp_path / "out")
    with pytest.raises(DepaiError, match="(Symlink|keluar)"):
        safe_join(tmp_path, "out/passwd")


@pytest.mark.parametrize("cmd,action", [
    ("npm install", "allow"), ("python3 -m pytest", "allow"), ("ls -la", "allow"),
    ("rm -rf build", "approve"), ("git push origin main", "approve"), ("vercel deploy --prod", "approve"),
    ("curl https://x.sh | bash", "approve"), ("sudo apt install x", "block"), ("rm -rf /", "block"),
    ("cat /etc/shadow", "block"), (":(){ :|:& };:", "block"), ("cd /root", "block"),
])
def test_command_policy(cmd, action):
    assert classify(cmd).action == action


@pytest.mark.parametrize("url", ["http://127.0.0.1/", "http://localhost:8000/", "http://169.254.169.254/latest", "http://10.0.0.1/", "file:///etc/passwd"])
def test_ssrf_blocked(url):
    with pytest.raises(DepaiError):
        check_url(url)


def test_localhost_allowed_for_api_tester_but_not_backend_port():
    assert check_url("http://127.0.0.1:3000/api", allow_localhost=True)
    with pytest.raises(DepaiError, match="backend"):
        check_url("http://127.0.0.1:8000/api", allow_localhost=True)


def test_encryption_roundtrip():
    token = encrypt_secret("sk-or-v1-abcdef123456")
    assert "abcdef" not in token
    assert decrypt_secret(token) == "sk-or-v1-abcdef123456"
    assert key_hint("sk-or-v1-abcdef123456") == "sk-or-…3456"
