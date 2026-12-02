"""Image generation untuk DEPAI V2 & V2.0.

Dua mesin nyata:
1. GRATIS (tanpa kredit OpenRouter): Pollinations (model FLUX dkk). Tanpa key memakai endpoint publik
   image.pollinations.ai; dengan POLLINATIONS_API_KEY memakai gen.pollinations.ai (tanpa watermark).
2. OpenRouter Images API: POST /api/v1/images {model, prompt, aspect_ratio} → data[].b64_json (atau url).

Saat CREDIT_SAVER aktif (default) mesin gratis dipakai lebih dulu, OpenRouter jadi cadangan — jadi gambar tetap bisa
dibuat walau kredit OpenRouter habis (0). Sebaliknya bila OpenRouter gagal (402 kredit habis, model down, dll.)
otomatis pindah ke mesin gratis. Gambar disimpan di tabel generated_images lalu disajikan lewat GET /api/images/{id}.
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
FREE_PUBLIC_URL = os.getenv("IMAGE_FREE_URL", "https://image.pollinations.ai/prompt/")
FREE_KEY_URL = os.getenv("IMAGE_FREE_KEY_URL", "https://gen.pollinations.ai/image/")
FREE_MODEL = os.getenv("IMAGE_FREE_MODEL", "flux")
FREE_ID = "pollinations/flux"
_SIZES = {"16:9": (1280, 720), "9:16": (720, 1280), "1:1": (1024, 1024), None: (1024, 1024)}


def free_first() -> bool:
    v = os.getenv("IMAGE_FREE_FIRST")
    if v is not None:
        return v.strip().lower() in {"1", "true", "yes", "on"}
    return settings.credit_saver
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


_FREE_LOCK = __import__("asyncio").Lock()
FREE_MAX_WAIT = int(os.getenv("IMAGE_FREE_MAX_WAIT", "60"))


async def generate_free(prompt: str, *, aspect_ratio: str | None = None, seed: int | None = None) -> list[tuple[str, bytes]]:
    """Gambar GRATIS lewat Pollinations — benar-benar dibuat model (bukan placeholder), tidak memakai kredit OpenRouter."""
    from urllib.parse import quote
    w, h = _SIZES.get(aspect_ratio, _SIZES[None])
    key = os.getenv("POLLINATIONS_API_KEY", "").strip()
    params = {"width": w, "height": h, "nologo": "true", "model": FREE_MODEL, "seed": seed if seed is not None else int(time.time()) % 100000}
    base = FREE_KEY_URL if key else FREE_PUBLIC_URL
    url = base + quote(prompt[:900], safe="")
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    last = "tidak ada respons"
    import asyncio
    import re as _re
    async with _FREE_LOCK:  # tanpa key: 1 gambar / ±45 dtk per IP server → antre agar tidak saling tabrak
        async with httpx.AsyncClient(timeout=httpx.Timeout(150, connect=20), follow_redirects=True) as c:
            for attempt in range(4):
                try:
                    r = await c.get(url, params=params, headers=headers)
                except httpx.HTTPError as exc:
                    last = exc.__class__.__name__
                    continue
                mime = r.headers.get("content-type", "").split(";")[0]
                if r.status_code == 200 and mime.startswith("image/") and 1000 < len(r.content) <= MAX_BYTES and mime != "image/svg+xml":
                    return [(mime, r.content)]
                last = f"HTTP {r.status_code}"
                if r.status_code == 402 or r.status_code == 429:
                    # batas gratis per IP: tunggu sesuai "Retry after Ns" lalu coba lagi (maks ±60 dtk)
                    m = _re.search(r"[Rr]etry after (\d+)", r.text or "")
                    wait = int(m.group(1)) + 1 if m else 46
                    if wait <= FREE_MAX_WAIT and attempt < 3:
                        await asyncio.sleep(wait)
                        continue
                    last = "batas gratis tercapai"
                    break
                if r.status_code in (500, 502, 503, 504) and attempt < 3:
                    await asyncio.sleep(2 + attempt * 3)
                    continue
                break
    raise ProviderError(f"Mesin gambar gratis sedang sibuk ({last}). Coba lagi sebentar.", code="provider_down", retryable=True)


async def generate_smart(api_key: str, model_key: str, prompt: str, *, aspect_ratio: str | None = None) -> dict:
    """Buat gambar dengan urutan hemat kredit. Return {caption, images, usage, model_id, model_name, free}."""
    async def paid():
        if not api_key:
            raise ProviderError("OpenRouter API key belum diatur.", code="missing_api_key")
        model = await pick_model(model_key)
        caption, imgs, usage = await generate(api_key, model, prompt, aspect_ratio=aspect_ratio)
        if not imgs:
            raise ProviderError("Model tidak mengembalikan gambar.", code="no_image", retryable=True)
        return {"caption": caption, "images": imgs, "usage": usage, "model_id": model["id"], "model_name": model.get("name") or model["id"], "free": False}

    async def free():
        imgs = await generate_free(prompt, aspect_ratio=aspect_ratio)
        return {"caption": "", "images": imgs, "usage": {}, "model_id": FREE_ID, "model_name": "FLUX (gratis, tanpa kredit)", "free": True}

    order = (free, paid) if free_first() else (paid, free)
    errors: list[str] = []
    for fn in order:
        try:
            return await fn()
        except ProviderError as exc:
            errors.append(exc.message)
            continue
    raise ProviderError("Gambar gagal dibuat. " + " | ".join(errors), code="image_failed", retryable=True)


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
