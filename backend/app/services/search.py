"""Web search nyata + pembaca halaman.

Urutan provider: Tavily → Brave → SearXNG → OpenRouter Web plugin (memakai OpenRouter key user).
Tidak ada hasil yang dikarang: jika semua provider gagal, error dikembalikan apa adanya.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone

import httpx
from bs4 import BeautifulSoup

from app.core.config import settings
from app.core.errors import DepaiError, ProviderError
from app.core.logging import log
from app.database import db
from app.security.crypto import decrypt_secret
from app.security.netguard import check_url
from app.services import openrouter

UA = "Mozilla/5.0 (compatible; DEPAI-AI/2.0; +https://github.com/depai)"


async def _user_secret(user_id, provider: str) -> str:
    row = await db.fetch_one("SELECT encrypted_key FROM api_configurations WHERE user_id=%s AND provider=%s", user_id, provider)
    return decrypt_secret(row["encrypted_key"]) if row else ""


async def _tavily(key: str, q: str, n: int, news: bool = False) -> list[dict]:
    body = {"api_key": key, "query": q, "max_results": n, "search_depth": "advanced" if news else "basic"}
    if news:
        body.update(topic="news", days=365)
    async with httpx.AsyncClient(timeout=30) as c:
        r = await c.post("https://api.tavily.com/search", json=body)
    r.raise_for_status()
    return [{"title": x.get("title", ""), "url": x["url"], "snippet": x.get("content", "")[:600],
             "published": x.get("published_date")} for x in r.json().get("results", [])]


async def _brave(key: str, q: str, n: int, news: bool = False) -> list[dict]:
    params = {"q": q, "count": n}
    async with httpx.AsyncClient(timeout=30) as c:
        r = await c.get("https://api.search.brave.com/res/v1/web/search", params=params,
                        headers={"X-Subscription-Token": key, "Accept": "application/json"})
    r.raise_for_status()
    return [{"title": x.get("title", ""), "url": x["url"], "snippet": re.sub("<[^>]+>", "", x.get("description", "")),
             "published": x.get("page_age") or x.get("age")} for x in r.json().get("web", {}).get("results", [])[:n]]


async def _searxng(base: str, q: str, n: int) -> list[dict]:
    async with httpx.AsyncClient(timeout=30) as c:
        r = await c.get(base.rstrip("/") + "/search", params={"q": q, "format": "json"})
    r.raise_for_status()
    return [{"title": x.get("title", ""), "url": x["url"], "snippet": x.get("content", ""), "published": x.get("publishedDate")}
            for x in r.json().get("results", [])[:n]]


async def _openrouter_web(user_id, q: str, n: int, news: bool = False) -> list[dict]:
    key = await openrouter.get_user_key(user_id)
    model = settings.search_fallback_model
    if not model:
        models = await openrouter.list_models()
        pick = [m["id"] for m in models if ":batch" not in m["id"] and m["id"].startswith(("openai/gpt-", "google/gemini", "anthropic/claude-haiku"))
                and ("mini" in m["id"] or "flash" in m["id"] or "haiku" in m["id"])]
        model = pick[0] if pick else "openai/gpt-4o-mini"
    data = await openrouter.chat(key, {
        "model": model, "max_tokens": 600,
        "plugins": [{"id": "web", "max_results": n}],
        "messages": [{"role": "user", "content": (f"Cari BERITA TERBARU di web (utamakan media berita terpercaya & tanggal terbaru) dan ringkas temuan untuk: {q}"
                                                   if news else f"Cari di web dan ringkas temuan untuk: {q}")}],
    })
    msg = (data.get("choices") or [{}])[0].get("message", {})
    out, seen = [], set()
    for a in msg.get("annotations") or []:
        uc = a.get("url_citation") or {}
        url = uc.get("url")
        if url and url not in seen:
            seen.add(url)
            out.append({"title": uc.get("title") or url, "url": url, "snippet": (uc.get("content") or "")[:600], "published": None})
    return out[:n]


async def web_search(user_id, query: str, n: int = 5, news: bool = False) -> dict:
    q = query.strip()[:400]
    if not q:
        raise DepaiError("Query pencarian kosong")
    attempts = []
    providers = []
    tav = settings.tavily_api_key or await _user_secret(user_id, "tavily")
    if tav:
        providers.append(("tavily", lambda: _tavily(tav, q, n, news)))
    brv = settings.brave_api_key or await _user_secret(user_id, "brave")
    if brv:
        providers.append(("brave", lambda: _brave(brv, q, n, news)))
    if settings.searxng_url:
        providers.append(("searxng", lambda: _searxng(settings.searxng_url, q, n)))
    providers.append(("openrouter-web", lambda: _openrouter_web(user_id, q, n, news)))
    for name, fn in providers:
        try:
            results = await fn()
            if results:
                return {"provider": name, "query": q, "results": results, "searched_at": datetime.now(timezone.utc).isoformat()}
            attempts.append(f"{name}: 0 hasil")
        except (httpx.HTTPError, ProviderError, DepaiError) as exc:
            log.warning("search provider %s failed: %s", name, exc)
            attempts.append(f"{name}: {getattr(exc, 'message', exc.__class__.__name__)}")
    raise ProviderError("Pencarian web gagal di semua provider. " + "; ".join(attempts), code="search_failed", retryable=True)


def _published(soup: BeautifulSoup) -> str | None:
    for attr, val in (("property", "article:published_time"), ("name", "date"), ("name", "pubdate"),
                      ("itemprop", "datePublished"), ("name", "publish-date")):
        tag = soup.find("meta", attrs={attr: val})
        if tag and tag.get("content"):
            return tag["content"]
    t = soup.find("time", attrs={"datetime": True})
    return t["datetime"] if t else None


async def read_webpage(url: str, max_chars: int = 12000) -> dict:
    check_url(url)
    async with httpx.AsyncClient(timeout=25, follow_redirects=False, headers={"User-Agent": UA}) as c:
        for _ in range(5):  # ikuti redirect manual agar setiap hop dicek SSRF
            r = await c.get(url)
            if r.is_redirect:
                url = str(r.next_request.url) if r.next_request else r.headers.get("location", "")
                check_url(url)
                continue
            break
    if r.status_code >= 400:
        raise DepaiError(f"Halaman mengembalikan status {r.status_code}")
    ctype = r.headers.get("content-type", "")
    raw = r.content[:3_000_000]
    if "html" not in ctype and "xml" not in ctype:
        if ctype.startswith("text/") or "json" in ctype:
            return {"url": url, "title": url, "published": None, "text": raw.decode(errors="replace")[:max_chars]}
        raise DepaiError(f"Tipe konten tidak didukung: {ctype}")
    soup = BeautifulSoup(raw, "html.parser")
    title = (soup.title.string or "").strip() if soup.title and soup.title.string else url
    desc = soup.find("meta", attrs={"name": "description"})
    published = _published(soup)
    for t in soup(["script", "style", "noscript", "svg", "nav", "footer", "header", "form", "iframe"]):
        t.decompose()
    main = soup.find("article") or soup.find("main") or soup.body or soup
    text = re.sub(r"\n{3,}", "\n\n", main.get_text("\n", strip=True))
    return {"url": url, "title": title[:300], "description": desc.get("content", "")[:500] if desc else "",
            "published": published, "text": text[:max_chars]}
