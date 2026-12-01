"""Enkripsi API key (Fernet = AES-128-CBC + HMAC-SHA256)."""
from __future__ import annotations

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import settings


def _fernet() -> Fernet:
    key = settings.encryption_key
    if not key:
        raise RuntimeError("ENCRYPTION_KEY belum diatur. Buat dengan: python -c \"from cryptography.fernet import Fernet;print(Fernet.generate_key().decode())\"")
    try:
        return Fernet(key.encode())
    except (ValueError, TypeError):
        # Izinkan passphrase bebas: turunkan menjadi kunci Fernet yang valid.
        derived = base64.urlsafe_b64encode(hashlib.sha256(key.encode()).digest())
        return Fernet(derived)


def encrypt_secret(plain: str) -> str:
    return _fernet().encrypt(plain.encode()).decode()


def decrypt_secret(token: str) -> str:
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken as exc:  # kunci enkripsi berubah / data rusak
        raise RuntimeError("Gagal mendekripsi API key. Periksa ENCRYPTION_KEY.") from exc


def key_hint(secret: str) -> str:
    s = secret.strip()
    if len(s) <= 10:
        return "•" * len(s)
    return f"{s[:6]}…{s[-4:]}"
