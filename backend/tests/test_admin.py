"""Tes login owner/admin (tanpa database)."""
from fastapi.testclient import TestClient

from app.api import admin_api
from app.main import app

H = {"X-DEPAI-Client": "web"}


def _client():
    # admin TIDAK butuh login user / ENCRYPTION_KEY / cookie
    admin_api._FAILS.clear()
    admin_api._OK_CACHE.clear()
    return TestClient(app)


def teardown_function(_):
    app.dependency_overrides.clear()


def test_admin_login_wrong_password():
    c = _client()
    r = c.post("/api/admin/login", json={"username": "OLPI STORE", "password": "salah"}, headers=H)
    assert r.status_code == 401
    assert c.get("/api/admin/overview", headers={"X-DEPAI-Admin-User": "OLPI STORE", "X-DEPAI-Admin-Pass": "salah"}).status_code == 401


def test_admin_login_ok_and_overview(monkeypatch):
    async def one(*a, **k): return {"n": 3}
    async def all_(*a, **k): return [{"email": "x@y.z"}]
    monkeypatch.setattr(admin_api.db, "fetch_one", one)
    monkeypatch.setattr(admin_api.db, "fetch_all", all_)
    c = _client()
    assert c.get("/api/admin/overview").status_code == 401
    r = c.post("/api/admin/login", json={"username": "olpi store", "password": "AYAKA12"}, headers=H)
    assert r.status_code == 200, r.text
    ov = c.get("/api/admin/overview", headers={"X-DEPAI-Admin-User": "OLPI%20STORE", "X-DEPAI-Admin-Pass": "AYAKA12"}).json()
    assert ov["stats"]["users"] == 3
    assert ov["links"]["base_url"] == "https://depai-v2.vercel.app"
    assert "whatsapp.com/channel" in ov["links"]["whatsapp_channel"]
    assert "AYAKA12" not in r.text


def test_admin_rate_limit():
    c = _client()
    for _ in range(8):
        c.post("/api/admin/login", json={"username": "x", "password": "y"}, headers=H)
    r = c.post("/api/admin/login", json={"username": "OLPI STORE", "password": "AYAKA12"}, headers=H)
    assert r.status_code == 429


def test_links_public():
    c = _client()
    assert c.get("/api/admin/links").json()["github"] == "https://github.com/pam873853-source"
