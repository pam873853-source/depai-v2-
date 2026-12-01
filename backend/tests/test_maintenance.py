"""Tes mode maintenance (database di-mock dengan penyimpanan in-memory)."""
import datetime as dt

from fastapi.testclient import TestClient

from app.api import admin_api
from app.main import app
from app.services import maintenance

H = {"X-DEPAI-Client": "web"}
ADMIN = {**H, "X-DEPAI-Admin-User": "OLPI%20STORE", "X-DEPAI-Admin-Pass": "AYAKA12"}


def _setup(monkeypatch):
    store = {}

    async def execute(sql, *params):
        if sql.startswith("INSERT INTO app_settings"):
            store[params[0]] = (params[1].obj, dt.datetime.now(dt.timezone.utc))
        return 1

    async def fetch_one(sql, *params):
        if "FROM app_settings" in sql and params[0] in store:
            v, t = store[params[0]]
            return {"value": v, "updated_at": t}
        return None
    monkeypatch.setattr(maintenance.db, "execute", execute)
    monkeypatch.setattr(maintenance.db, "fetch_one", fetch_one)
    monkeypatch.setattr(maintenance, "CACHE_TTL", 0)
    maintenance._cache.update(at=0.0, state=None)
    admin_api._FAILS.clear()
    admin_api._OK_CACHE.clear()
    return TestClient(app), store


def test_maintenance_blocks_users_but_not_owner(monkeypatch):
    c, store = _setup(monkeypatch)
    assert c.get("/api/maintenance").json()["enabled"] is False
    # user biasa tidak bisa menyalakan maintenance
    assert c.put("/api/admin/maintenance", json={"enabled": True}, headers=H).status_code == 401
    r = c.put("/api/admin/maintenance", json={"enabled": True, "message": ""}, headers=ADMIN)
    assert r.status_code == 200 and r.json()["enabled"] is True and r.json()["started_at"]
    assert store["maintenance"][0]["enabled"] is True  # tersimpan di database

    st = c.get("/api/maintenance").json()
    assert st["enabled"] is True and st["admin"] is False and "DEPAI V2 sedang dalam perbaikan" in st["message"]
    # kirim pesan oleh user biasa → 503 maintenance
    r = c.post("/api/chat/stream", json={"message": "halo"}, headers=H)
    assert r.status_code == 503 and r.json()["error"]["code"] == "maintenance"
    assert "DEPAI V2 sedang dalam perbaikan" in r.json()["error"]["message"]
    assert c.get("/api/conversations").status_code == 503
    # password admin salah tetap diblokir
    assert c.get("/api/conversations", headers={**H, "X-DEPAI-Admin-User": "OLPI STORE", "X-DEPAI-Admin-Pass": "x"}).status_code == 503
    # owner tetap bisa akses (lolos guard → lanjut ke auth user biasa = 401, bukan 503)
    assert c.get("/api/conversations", headers=ADMIN).status_code == 401
    assert c.get("/api/maintenance", headers=ADMIN).json()["admin"] is True
    assert c.get("/api/health").status_code != 503

    r = c.put("/api/admin/maintenance", json={"enabled": False}, headers=ADMIN)
    assert r.json()["enabled"] is False and r.json()["started_at"] is None
    assert c.get("/api/conversations").status_code == 401  # normal lagi


def test_custom_message(monkeypatch):
    c, _ = _setup(monkeypatch)
    c.put("/api/admin/maintenance", json={"enabled": True, "message": "Update besar, kembali jam 20.00"}, headers=ADMIN)
    assert c.post("/api/chat/stream", json={}, headers=H).json()["error"]["message"] == "Update besar, kembali jam 20.00"
