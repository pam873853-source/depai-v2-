"""Ekstraksi arsip yang aman: ZIP Slip, zip bomb, symlink, batas jumlah file.

Arsip TIDAK PERNAH dieksekusi — hanya dibaca dan diekstrak sebagai data.
"""
from __future__ import annotations

import shutil
import stat
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from app.core.config import settings
from app.core.errors import DepaiError

# File yang di-skip saat ekstraksi (artefak OS / dependency berat)
SKIP_PARTS = {"__MACOSX", ".DS_Store", "Thumbs.db"}
SKIP_DIRS = {"node_modules", ".git", "__pycache__", ".venv", "venv", ".next", "dist-cache"}
BLOCKED_EXT = {".exe", ".dll", ".scr", ".bat", ".cmd", ".msi", ".com", ".vbs", ".ps1xml", ".jar", ".apk", ".so", ".dylib"}


@dataclass
class ExtractReport:
    files: list[str] = field(default_factory=list)
    skipped: list[dict] = field(default_factory=list)
    total_bytes: int = 0
    root_stripped: str | None = None


def _safe_member(name: str) -> str | None:
    n = name.replace("\\", "/")
    if n.startswith("/") or (len(n) > 1 and n[1] == ":"):
        raise DepaiError(f"Arsip ditolak: path absolut terdeteksi ({name})")
    parts = PurePosixPath(n).parts
    if any(p == ".." for p in parts):
        raise DepaiError(f"Arsip ditolak: percobaan ZIP Slip terdeteksi ({name})")
    if any(p in SKIP_PARTS for p in parts):
        return None
    return "/".join(p for p in parts if p not in ("", "."))


def _check_limits(count: int, total: int, compressed: int) -> None:
    if count > settings.max_archive_files:
        raise DepaiError(f"Arsip berisi terlalu banyak file ({count} > {settings.max_archive_files})")
    if total > settings.max_extract_mb * 1024 * 1024:
        raise DepaiError(f"Ukuran hasil ekstraksi melebihi batas {settings.max_extract_mb} MB")
    if compressed > 0 and total / compressed > settings.max_compression_ratio and total > 10 * 1024 * 1024:
        raise DepaiError("Arsip ditolak: rasio kompresi mencurigakan (indikasi zip bomb)")


def _write_member(dest: Path, rel: str, reader, size_limit: int, report: ExtractReport) -> None:
    target = (dest / rel).resolve()
    if dest.resolve() not in target.parents:
        raise DepaiError(f"Arsip ditolak: path keluar folder tujuan ({rel})")
    target.parent.mkdir(parents=True, exist_ok=True)
    written = 0
    with open(target, "wb") as out:
        while True:
            chunk = reader.read(65536)
            if not chunk:
                break
            written += len(chunk)
            if report.total_bytes + written > size_limit:
                out.close()
                target.unlink(missing_ok=True)
                raise DepaiError(f"Ukuran hasil ekstraksi melebihi batas {settings.max_extract_mb} MB")
            out.write(chunk)
    report.total_bytes += written
    report.files.append(rel)


def _skip(rel: str, report: ExtractReport) -> bool:
    parts = PurePosixPath(rel).parts
    if any(p in SKIP_DIRS for p in parts):
        report.skipped.append({"path": rel, "reason": "folder dependency/VCS dilewati"})
        return True
    if PurePosixPath(rel).suffix.lower() in BLOCKED_EXT:
        report.skipped.append({"path": rel, "reason": "tipe file executable diblokir"})
        return True
    return False


def extract_zip(archive: Path, dest: Path) -> ExtractReport:
    report = ExtractReport()
    limit = settings.max_extract_mb * 1024 * 1024
    try:
        zf = zipfile.ZipFile(archive)
    except zipfile.BadZipFile:
        raise DepaiError("File ZIP rusak atau bukan ZIP yang valid")
    with zf:
        infos = zf.infolist()
        total = sum(i.file_size for i in infos)
        comp = sum(i.compress_size for i in infos)
        _check_limits(len(infos), total, comp)
        for info in infos:
            if info.flag_bits & 0x1:
                raise DepaiError("ZIP terenkripsi/berpassword tidak didukung")
            rel = _safe_member(info.filename)
            if rel is None or info.is_dir() or not rel:
                continue
            mode = (info.external_attr >> 16) & 0xFFFF
            if stat.S_ISLNK(mode):
                report.skipped.append({"path": rel, "reason": "symlink diblokir"})
                continue
            if _skip(rel, report):
                continue
            with zf.open(info) as src:
                _write_member(dest, rel, src, limit, report)
    _strip_single_root(dest, report)
    return report


def extract_7z(archive: Path, dest: Path) -> ExtractReport:
    try:
        import py7zr
    except ImportError:
        raise DepaiError("Dukungan 7Z belum terpasang (pip install py7zr)")
    report = ExtractReport()
    limit = settings.max_extract_mb * 1024 * 1024
    try:
        with py7zr.SevenZipFile(archive, "r") as z:
            if z.needs_password():
                raise DepaiError("Arsip 7Z berpassword tidak didukung")
            infos = z.list()
            total = sum(i.uncompressed or 0 for i in infos)
            _check_limits(len(infos), total, archive.stat().st_size)
            names = []
            for i in infos:
                rel = _safe_member(i.filename)
                if rel and not i.is_directory and not i.is_symlink and not _skip(rel, report):
                    names.append(i.filename)
            tmp = dest.parent / (dest.name + ".7ztmp")
            tmp.mkdir(parents=True, exist_ok=True)
            z.extract(path=tmp, targets=names)
        for name in names:
            rel = _safe_member(name)
            src = (tmp / name).resolve()
            if tmp.resolve() not in src.parents or not src.is_file():
                continue
            with open(src, "rb") as fh:
                _write_member(dest, rel, fh, limit, report)
        shutil.rmtree(tmp, ignore_errors=True)
    except py7zr.exceptions.Bad7zFile:
        raise DepaiError("File 7Z rusak atau tidak valid")
    _strip_single_root(dest, report)
    return report


def extract_rar(archive: Path, dest: Path) -> ExtractReport:
    try:
        import rarfile
    except ImportError:
        raise DepaiError("Dukungan RAR belum terpasang (pip install rarfile + binary unrar/bsdtar)")
    report = ExtractReport()
    limit = settings.max_extract_mb * 1024 * 1024
    try:
        with rarfile.RarFile(archive) as rf:
            if rf.needs_password():
                raise DepaiError("Arsip RAR berpassword tidak didukung")
            infos = rf.infolist()
            _check_limits(len(infos), sum(i.file_size for i in infos), sum(i.compress_size for i in infos))
            for info in infos:
                rel = _safe_member(info.filename)
                if rel is None or info.is_dir() or not rel or info.is_symlink() or _skip(rel, report):
                    continue
                with rf.open(info) as src:
                    _write_member(dest, rel, src, limit, report)
    except rarfile.RarCannotExec:
        raise DepaiError("Server belum memiliki tool 'unrar' atau 'bsdtar' untuk membuka RAR")
    except rarfile.BadRarFile:
        raise DepaiError("File RAR rusak atau tidak valid")
    _strip_single_root(dest, report)
    return report


def extract_archive(archive: Path, dest: Path, ext: str) -> ExtractReport:
    dest.mkdir(parents=True, exist_ok=True)
    ext = ext.lower()
    if ext == ".zip":
        return extract_zip(archive, dest)
    if ext == ".7z":
        return extract_7z(archive, dest)
    if ext == ".rar":
        return extract_rar(archive, dest)
    raise DepaiError(f"Format arsip {ext} tidak didukung")


def _strip_single_root(dest: Path, report: ExtractReport) -> None:
    """Jika semua file berada dalam satu folder root (project.zip/project/...), ratakan."""
    entries = [p for p in dest.iterdir()]
    if len(entries) == 1 and entries[0].is_dir():
        root = entries[0]
        tmp = dest.parent / (dest.name + ".flatten")
        root.rename(tmp)
        for child in tmp.iterdir():
            child.rename(dest / child.name)
        tmp.rmdir()
        prefix = root.name + "/"
        report.root_stripped = root.name
        report.files = [f[len(prefix):] if f.startswith(prefix) else f for f in report.files]


def create_zip(src_dir: Path, out_file: Path, *, exclude_dirs: set[str] | None = None) -> int:
    exclude = exclude_dirs if exclude_dirs is not None else {"node_modules", ".git", "__pycache__", ".venv"}
    out_file.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with zipfile.ZipFile(out_file, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in sorted(src_dir.rglob("*")):
            rel = p.relative_to(src_dir)
            if any(part in exclude for part in rel.parts) or p.is_symlink() or not p.is_file():
                continue
            zf.write(p, rel.as_posix())
            count += 1
    return count
