"""Eksekusi perintah dalam sandbox yang terisolasi.

Backend:
- local  : subprocess dengan cwd = workspace project, env minimal, rlimit CPU/memori/ukuran file,
           timeout, dan kill seluruh process group. Cocok untuk development / server khusus.
- docker : setiap perintah dijalankan dalam container sekali pakai (--network none opsional,
           --memory, --cpus, --pids-limit, user non-root). DIREKOMENDASIKAN untuk production.
"""
from __future__ import annotations

import asyncio
import os
import shlex
import signal
import time
from dataclasses import dataclass
from pathlib import Path

from app.core.config import settings
from app.core.logging import log


@dataclass
class RunResult:
    exit_code: int | None
    stdout: str
    stderr: str
    duration_ms: int
    timed_out: bool = False
    truncated: bool = False
    pid: int | None = None

    def as_text(self) -> str:
        parts = []
        if self.stdout:
            parts.append(f"[stdout]\n{self.stdout}")
        if self.stderr:
            parts.append(f"[stderr]\n{self.stderr}")
        status = "TIMEOUT" if self.timed_out else f"exit code {self.exit_code}"
        parts.append(f"[{status} · {self.duration_ms} ms]")
        return "\n".join(parts)


def _limit(text: bytes) -> tuple[str, bool]:
    s = text.decode("utf-8", errors="replace")
    m = settings.sandbox_max_output
    if len(s) > m:
        half = m // 2
        return s[:half] + f"\n…[{len(s) - m} karakter dipotong]…\n" + s[-half:], True
    return s, False


def _preexec():  # pragma: no cover - berjalan di proses anak
    import resource
    os.setsid()
    mem = settings.sandbox_memory_mb * 1024 * 1024
    for res, val in ((resource.RLIMIT_AS, mem * 4), (resource.RLIMIT_FSIZE, 512 * 1024 * 1024),
                     (resource.RLIMIT_CPU, settings.sandbox_timeout * 4)):
        try:
            resource.setrlimit(res, (val, val))
        except (ValueError, OSError):
            pass


def _env(cwd: Path) -> dict:
    home = cwd.parent / ".home"
    home.mkdir(parents=True, exist_ok=True)
    path = os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin")
    return {
        "PATH": path, "HOME": str(home), "LANG": "C.UTF-8", "TERM": "dumb",
        "PYTHONUNBUFFERED": "1", "npm_config_cache": str(home / ".npm"),
        "PIP_DISABLE_PIP_VERSION_CHECK": "1", "CI": "1",
    }


def _wrap(command: str, cwd: Path) -> tuple[list[str], dict | None, Path | None]:
    if settings.sandbox_backend == "docker":
        net = "bridge" if settings.sandbox_allow_network else "none"
        args = [
            "docker", "run", "--rm", "-i", f"--network={net}",
            f"--memory={settings.sandbox_memory_mb}m", "--cpus=1", "--pids-limit=256",
            "--user", "1000:1000", "--security-opt", "no-new-privileges",
            "-v", f"{cwd}:/workspace", "-w", "/workspace",
            settings.sandbox_docker_image, "bash", "-lc", command,
        ]
        return args, None, None
    return ["bash", "-c", command], _env(cwd), cwd


async def run_command(command: str, cwd: Path, timeout: int | None = None) -> RunResult:
    timeout = min(timeout or settings.sandbox_timeout, settings.sandbox_timeout * 5)
    args, env, workdir = _wrap(command, cwd)
    start = time.monotonic()
    proc = await asyncio.create_subprocess_exec(
        *args, cwd=str(workdir or cwd), env=env, stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        preexec_fn=_preexec if settings.sandbox_backend == "local" else None,
    )
    timed_out = False
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except asyncio.TimeoutError:
        timed_out = True
        _kill_group(proc.pid)
        out, err = await proc.communicate()
    except asyncio.CancelledError:
        _kill_group(proc.pid)
        raise
    so, t1 = _limit(out)
    se, t2 = _limit(err)
    return RunResult(proc.returncode, so, se, int((time.monotonic() - start) * 1000), timed_out, t1 or t2)


def _kill_group(pid: int) -> None:
    try:
        os.killpg(pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


# ------------------------------------------------------------------ background processes
_BG: dict[str, list[dict]] = {}
BG_MAX_LIFETIME = 15 * 60


async def start_background(project_id: str, command: str, cwd: Path, log_dir: Path) -> dict:
    log_dir.mkdir(parents=True, exist_ok=True)
    logf = log_dir / f"bg-{int(time.time() * 1000)}.log"
    fh = open(logf, "wb")
    args, env, workdir = _wrap(command, cwd)
    proc = await asyncio.create_subprocess_exec(
        *args, cwd=str(workdir or cwd), env=env, stdin=asyncio.subprocess.DEVNULL, stdout=fh, stderr=fh,
        preexec_fn=_preexec if settings.sandbox_backend == "local" else None,
    )
    entry = {"pid": proc.pid, "command": command, "log": str(logf), "started": time.time(), "proc": proc}
    _BG.setdefault(project_id, []).append(entry)

    async def reaper():
        try:
            await asyncio.wait_for(proc.wait(), timeout=BG_MAX_LIFETIME)
        except asyncio.TimeoutError:
            _kill_group(proc.pid)
        finally:
            fh.close()
    asyncio.create_task(reaper())
    await asyncio.sleep(3)
    return {"pid": proc.pid, "running": proc.returncode is None, "log_tail": read_log_tail(logf)}


def read_log_tail(path: Path, n: int = 4000) -> str:
    try:
        data = Path(path).read_bytes()[-n:]
        return data.decode("utf-8", errors="replace")
    except OSError:
        return ""


def list_background(project_id: str) -> list[dict]:
    out = []
    for e in _BG.get(project_id, []):
        out.append({"pid": e["pid"], "command": e["command"], "running": e["proc"].returncode is None,
                    "exit_code": e["proc"].returncode, "started": e["started"], "log_tail": read_log_tail(Path(e["log"]), 2000)})
    return out


def stop_background(project_id: str, pid: int | None = None) -> int:
    n = 0
    for e in _BG.get(project_id, []):
        if (pid is None or e["pid"] == pid) and e["proc"].returncode is None:
            _kill_group(e["pid"])
            n += 1
    if pid is None:
        _BG.pop(project_id, None)
    log.info("stopped %s background processes for project %s", n, project_id)
    return n


def docker_available() -> bool:
    return any(Path(p, "docker").exists() for p in os.environ.get("PATH", "").split(":"))


def quote(s: str) -> str:
    return shlex.quote(s)
