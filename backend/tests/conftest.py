import os
import socket
import tempfile
import threading
import time

import pytest

FAKE_PORT = int(os.getenv("FAKE_OPENROUTER_PORT", "8765"))
os.environ["DATABASE_URL"] = os.getenv("TEST_DATABASE_URL", "postgresql://depai:depai@localhost/depai_test")
os.environ["OPENROUTER_BASE_URL"] = f"http://127.0.0.1:{FAKE_PORT}/api/v1"
os.environ["ENCRYPTION_KEY"] = "test-encryption-passphrase"
os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="depai-test-")
os.environ["OPENROUTER_API_KEY"] = ""
os.environ["TAVILY_API_KEY"] = ""
os.environ["BRAVE_API_KEY"] = ""
os.environ["SEARXNG_URL"] = ""
os.environ["SEARCH_FALLBACK_MODEL"] = "openai/gpt-test-mini"
os.environ["IMAGE_FREE_FIRST"] = "0"  # tes default: OpenRouter dulu (mesin gratis di-mock per tes)
os.environ["IMAGE_FREE_URL"] = f"http://127.0.0.1:{FAKE_PORT}/free-image/"


def _start_fake():
    import uvicorn
    from tests.fake_openrouter import app
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=FAKE_PORT, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(50):
        try:
            socket.create_connection(("127.0.0.1", FAKE_PORT), 0.2).close()
            return
        except OSError:
            time.sleep(0.1)
    raise RuntimeError("fake openrouter gagal start")


_start_fake()


@pytest.fixture(scope="session")
def client():
    import psycopg
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as c:
        c.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app, headers={"X-DEPAI-Client": "web"}) as c:
        yield c


_counter = {"n": 0}


@pytest.fixture
def user(client):
    _counter["n"] += 1
    email = f"user{_counter['n']}_{int(time.time()*1000)}@test.dev"
    client.cookies.clear()
    r = client.post("/api/auth/register", json={"email": email, "password": "rahasia123", "display_name": "Tester"})
    assert r.status_code == 200, r.text
    return {"email": email, **r.json()["user"]}


@pytest.fixture
def with_key(client, user):
    from tests.fake_openrouter import VALID
    r = client.put("/api/settings/api-keys/openrouter", json={"api_key": VALID})
    assert r.status_code == 200, r.text
    return user


def stream_events(client, payload):
    import json
    events = []
    with client.stream("POST", "/api/chat/stream", json=payload) as r:
        assert r.status_code == 200
        for line in r.iter_lines():
            if line.startswith("data: "):
                events.append(json.loads(line[6:]))
    return events


@pytest.fixture(autouse=True)
def _maintenance_off(request):
    """Selain tes maintenance: anggap maintenance nonaktif (tanpa query database)."""
    if request.module.__name__.endswith("test_maintenance"):
        yield
        return
    from app.services import maintenance
    maintenance._cache.update(at=time.monotonic() + 1e9, state=maintenance._off())
    yield
    maintenance._cache.update(at=0.0, state=None)
