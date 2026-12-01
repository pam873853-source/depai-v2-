"""Image generation untuk DEPAI V2 & V2.0 lewat model gambar OpenRouter.

OpenRouter Images API: POST /api/v1/images {model, prompt, aspect_ratio} → data[].b64_json (atau url). Gambar disimpan di tabel
generated_images (bukan disk /tmp) lalu disajikan lewat GET /api/images/{id}.
"""
from __future__ import annotations

import base64
import fnmatch
import os
import re
import time

import httpx

from app.core.config import settings
from app.core.errors import ProviderError
from app.database import db
from app.services import openrouter

# urutan preferensi model gambar per profil (pola fnmatch, yang pertama tersedia dipakai)
PREFS = {
    "depai-v2": ("google/gemini-2.5-flash-image", "google/gemini-3.1-flash-lite-image", "google/gemini-3.1-flash-image",
                 "black-forest-labs/flux-3-image-klein", "google/gemini-*-image*", "*"),
    "depai-v2.0": ("google/gemini-3.1-flash-image", "google/gemini-3-pro-image", "google/gemini-nano-banana*",
                   "openai/gpt-image-2", "google/gemini-*-image*", "*"),
}
MAX_BYTES = 8 * 1024 * 1024
_MODELS: dict = {"at": 0.0, "data": []}

_IMG_WORDS = r"(gambar|foto|image|picture|ilustrasi|logo|poster|wallpaper|lukisan|sketsa|avatar|icon|ikon|banner|desain|stiker|sticker|anime|art)"
_VERBS = r"(buat(kan|in)?|bikin(kan|in)?|generate|hasilkan|ciptakan|create|draw|gambarkan|lukis(kan)?|render|design|desainkan|make)"
_INTENT = re.compile(rf"\b{_VERBS}\b[^.\n]{{0,40}}\b{_IMG_WORDS}\b|\b(gambarkan|lukiskan|text[- ]to[- ]image|txt2img)\b", re.I)
_NOT = re.compile(r"\b(kode|code|html|css|svg|script|python|javascript|react|program|website|web|api|fungsi|function|mermaid|diagram kode)\b", re.I)


def is_image_request(text: str) -> bool:
    """Deteksi permintaan 'buat gambar …' (bukan permintaan membuat kode yang menampilkan gambar)."""
    t = (text or "").strip()
    if not t or len(t) > 2000:
        return False
    return bool(_INTENT.search(t)) and not _NOT.search(t)


async def list_image_models() -> list[dict]:
    """GET /api/v1/images/models (Images API khusus OpenRouter), di-cache 10 menit."""
    if _MODELS["data"] and time.time() - _MODELS["at"] < 600:
        return _MODELS["data"]
    try:
        async with httpx.AsyncClient(timeout=20) as c:
            r = await c.get(f"{settings.openrouter_base_url}/images/models")
        data = [m for m in (r.json().get("data") or []) if not m["id"].endswith(":free") and not m["id"].startswith("openrouter/")] \
            if r.status_code == 200 else []
    except (httpx.HTTPError, ValueError):
        data = []
    if data:
        _MODELS.update(at=time.time(), data=data)
    return data or _MODELS["data"]


async def pick_model(model_key: str) -> dict:
    models = await list_image_models()
    ids = {m["id"]: m for m in models}
    env = os.getenv("IMAGE_MODEL", "").strip()
    if env:
        return ids.get(env) or {"id": env, "name": env, "supported_parameters": {"aspect_ratio": {}}}
    for pat in PREFS.get(model_key, PREFS["depai-v2"]):
        for m in models:
            if fnmatch.fnmatch(m["id"], pat):
                return m
    # daftar model tidak bisa diambil: pakai default yang umum tersedia
    return {"id": "google/gemini-2.5-flash-image", "name": "Gemini 2.5 Flash Image", "supported_parameters": {"aspect_ratio": {}}}


async def generate(api_key: str, model: dict, prompt: str, *, aspect_ratio: str | None = None) -> tuple[str, list[tuple[str, bytes]], dict]:
    """POST /api/v1/images → [(mime, bytes)]. Return (teks pendamping, gambar, usage)."""
    payload: dict = {"model": model["id"], "prompt": prompt[:4000], "n": 1}
    sp = model.get("supported_parameters") or {}
    if aspect_ratio and "aspect_ratio" in sp:
        payload["aspect_ratio"] = aspect_ratio
    async with httpx.AsyncClient(timeout=httpx.Timeout(180, connect=20)) as c:
        try:
            r = await c.post(f"{settings.openrouter_base_url}/images", headers=openrouter._headers(api_key), json=payload)
        except httpx.TimeoutException:
            raise ProviderError("Pembuatan gambar terlalu lama (timeout). Coba lagi.", code="timeout", retryable=True)
        except httpx.HTTPError as exc:
            raise ProviderError(f"Koneksi ke OpenRouter gagal: {exc.__class__.__name__}", code="network_error", retryable=True)
    if r.status_code != 200:
        raise openrouter.friendly_error(r.status_code, r.text)
    data = r.json()
    imgs: list[tuple[str, bytes]] = []
    async with httpx.AsyncClient(timeout=60) as c:
        for it in data.get("data") or []:
            mime = it.get("media_type") or "image/png"
            if it.get("b64_json"):
                try:
                    raw = base64.b64decode(it["b64_json"])
                except ValueError:
                    continue
            elif it.get("url"):
                try:
                    rr = await c.get(it["url"])
                    raw = rr.content if rr.status_code == 200 else b""
                    mime = it.get("media_type") or rr.headers.get("content-type", "image/png").split(";")[0]
                except httpx.HTTPError:
                    continue
            else:
                continue
            if 0 < len(raw) <= MAX_BYTES and mime.startswith("image/") and mime != "image/svg+xml":
                imgs.append((mime, raw))
    return "", imgs, data.get("usage") or {}


async def save(user_id, conversation_id, message_id, prompt: str, model_id: str, mime: str, data: bytes) -> str:
    row = await db.fetch_one(
        "INSERT INTO generated_images (user_id, conversation_id, message_id, prompt, model_id, mime_type, data) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING id", user_id, conversation_id, message_id, prompt[:2000], model_id, mime, data)
    return str(row["id"])


def aspect_from_text(text: str) -> str | None:
    t = text.lower()
    if re.search(r"\b(16:9|landscape|lanskap|wallpaper (pc|laptop|desktop)|banner|youtube thumbnail|thumbnail)\b", t):
        return "16:9"
    if re.search(r"\b(9:16|portrait|potret|story|reels|tiktok|wallpaper (hp|ponsel|android|iphone))\b", t):
        return "9:16"
    if re.search(r"\b(1:1|square|persegi|avatar|logo|ikon|icon|pp|profile picture)\b", t):
        return "1:1"
    return None
