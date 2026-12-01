"""Tes image generation (OpenRouter Images API di-mock)."""
import asyncio
import base64
import json

import httpx

from app.services import images

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")


def test_intent_detection():
    assert images.is_image_request("buatkan gambar kucing astronot")
    assert images.is_image_request("bikin logo OLPI STORE warna biru")
    assert images.is_image_request("generate image of a red dragon")
    assert not images.is_image_request("buat kode html untuk menampilkan gambar")
    assert not images.is_image_request("apa itu gambar vektor?")
    assert images.aspect_from_text("wallpaper hp anime") == "9:16"


def test_generate_calls_images_api(monkeypatch):
    seen = {}

    def handler(req: httpx.Request):
        seen["url"] = str(req.url)
        seen["body"] = json.loads(req.content)
        seen["auth"] = req.headers.get("authorization")
        return httpx.Response(200, json={"data": [{"b64_json": base64.b64encode(PNG).decode(), "media_type": "image/png"}],
                                         "usage": {"cost": 0.04}})

    real = httpx.AsyncClient
    monkeypatch.setattr(images.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    model = {"id": "google/gemini-2.5-flash-image", "supported_parameters": {"aspect_ratio": {}}}
    text, imgs, usage = asyncio.run(images.generate("sk-test", model, "kucing lucu", aspect_ratio="1:1"))
    assert seen["url"].endswith("/images")
    assert seen["body"] == {"model": "google/gemini-2.5-flash-image", "prompt": "kucing lucu", "n": 1, "aspect_ratio": "1:1"}
    assert seen["auth"] == "Bearer sk-test"
    assert imgs == [("image/png", PNG)]
    assert usage["cost"] == 0.04


def test_generate_rejects_svg(monkeypatch):
    def handler(req):
        return httpx.Response(200, json={"data": [{"b64_json": base64.b64encode(b"<svg onload=alert(1)>").decode(), "media_type": "image/svg+xml"}]})
    real = httpx.AsyncClient
    monkeypatch.setattr(images.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    _, imgs, _ = asyncio.run(images.generate("k", {"id": "x"}, "logo"))
    assert imgs == []
