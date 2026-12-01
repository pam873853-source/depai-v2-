"""Perlindungan path traversal untuk workspace."""
from __future__ import annotations

import os
from pathlib import Path, PurePosixPath

from app.core.errors import DepaiError


def normalize_rel(path: str) -> str:
    p = (path or "").replace("\\", "/").strip()
    while p.startswith("./"):
        p = p[2:]
    p = p.lstrip("/")
    if p in ("", "."):
        return ""
    parts = PurePosixPath(p).parts
    if any(part == ".." for part in parts) or any(":" in part for part in parts[:1] if len(part) == 2):
        raise DepaiError(f"Path tidak diizinkan: {path}")
    if "\x00" in p:
        raise DepaiError("Path mengandung karakter terlarang")
    return "/".join(parts)


def safe_join(root: Path, rel: str) -> Path:
    rel = normalize_rel(rel)
    root_r = root.resolve()
    target = (root_r / rel).resolve() if rel else root_r
    if target != root_r and root_r not in target.parents:
        raise DepaiError(f"Path keluar dari workspace: {rel}")
    # tolak symlink yang mengarah keluar
    cur = root_r
    for part in PurePosixPath(rel).parts if rel else ():
        cur = cur / part
        if cur.is_symlink():
            real = Path(os.path.realpath(cur))
            if real != root_r and root_r not in real.parents:
                raise DepaiError("Symlink keluar workspace ditolak")
    return target
