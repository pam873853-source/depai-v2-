"""Perlindungan SSRF untuk webpage_reader & api_tester."""
from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlparse

from app.core.config import settings
from app.core.errors import DepaiError


def _is_private(ip: str) -> bool:
    a = ipaddress.ip_address(ip)
    return a.is_private or a.is_loopback or a.is_link_local or a.is_reserved or a.is_multicast or a.is_unspecified


def check_url(url: str, *, allow_localhost: bool = False) -> str:
    u = urlparse(url)
    if u.scheme not in ("http", "https"):
        raise DepaiError("Hanya URL http/https yang diizinkan")
    host = u.hostname
    if not host:
        raise DepaiError("URL tidak valid")
    try:
        infos = socket.getaddrinfo(host, u.port or (443 if u.scheme == "https" else 80))
    except socket.gaierror:
        raise DepaiError(f"Host tidak ditemukan: {host}")
    for info in infos:
        ip = info[4][0]
        if _is_private(ip):
            loopback = ipaddress.ip_address(ip).is_loopback
            if allow_localhost and loopback:
                if (u.port or 80) == settings.app_port:
                    raise DepaiError("Akses ke port backend DEPAI sendiri tidak diizinkan")
                continue
            raise DepaiError("Akses ke alamat jaringan internal/privat diblokir (perlindungan SSRF)")
    return url
