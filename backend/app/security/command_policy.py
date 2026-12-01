"""Klasifikasi perintah terminal: diizinkan, butuh persetujuan, atau diblokir."""
from __future__ import annotations

import re
import shlex
from dataclasses import dataclass

BLOCKED_PATTERNS = [
    (r"\bsudo\b|\bsu\s", "Perintah dengan hak akses root tidak diizinkan di sandbox"),
    (r"\b(shutdown|reboot|halt|poweroff|mkfs|fdisk|mount|umount)\b", "Perintah sistem berbahaya diblokir"),
    (r":\(\)\s*\{.*\};\s*:", "Fork bomb diblokir"),
    (r"\brm\s+(-[a-zA-Z]*\s+)*(/|~|\$HOME)(\s|$)", "Menghapus root/home diblokir"),
    (r"/etc/(passwd|shadow|sudoers)", "Akses file sistem sensitif diblokir"),
    (r"\b(nc|ncat|netcat)\b.*\s-e\s", "Reverse shell diblokir"),
    (r"\bdd\s+if=.*of=/dev/", "Menulis langsung ke device diblokir"),
    (r"(\.\./){2,}|\bcd\s+/(?!workspace)", "Keluar dari folder workspace tidak diizinkan"),
]

APPROVAL_PATTERNS = [
    (r"\brm\b|\brmdir\b|\bunlink\b|\bshred\b", "Menghapus file/folder"),
    (r"\bgit\s+(push|reset\s+--hard|clean)", "Operasi git yang mengubah remote/riwayat"),
    (r"\b(npm|pnpm|yarn)\s+publish\b|\btwine\s+upload\b", "Mempublikasikan package"),
    (r"\b(vercel|netlify|firebase|fly|heroku|railway)\b.*\b(deploy|up|--prod)\b|\bdeploy\b", "Deployment"),
    (r"\bchmod\b|\bchown\b", "Mengubah izin file"),
    (r"(curl|wget)[^|]*\|\s*(ba)?sh", "Menjalankan script dari internet"),
    (r"\bmv\b.*\b(\.env|package\.json|requirements\.txt|docker-compose\.ya?ml)\b", "Memindahkan file konfigurasi penting"),
    (r">\s*\.env\b|\bkill(all)?\b|\bpkill\b", "Mengubah konfigurasi/proses penting"),
]


@dataclass
class Verdict:
    action: str  # allow | approve | block
    reason: str = ""


def classify(command: str) -> Verdict:
    cmd = command.strip()
    if not cmd:
        return Verdict("block", "Perintah kosong")
    for pat, reason in BLOCKED_PATTERNS:
        if re.search(pat, cmd):
            return Verdict("block", reason)
    for pat, reason in APPROVAL_PATTERNS:
        if re.search(pat, cmd):
            return Verdict("approve", reason)
    try:
        shlex.split(cmd)
    except ValueError:
        return Verdict("block", "Sintaks perintah tidak valid")
    return Verdict("allow")
