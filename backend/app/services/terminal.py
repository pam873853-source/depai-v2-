"""Terminal DEPAI real-time — shell bash SUNGGUHAN di dalam pseudo-terminal (PTY).

Bukan simulasi: setiap sesi adalah proses `bash` nyata (atau container Docker bila SANDBOX_BACKEND=docker)
yang berjalan di folder project. Output dikirim ke browser per-byte secara langsung (SSE), input keyboard
diteruskan apa adanya ke PTY, sehingga `cd`, variabel environment, program interaktif (python, node REPL,
npm init, vim, htop), warna ANSI, Ctrl+C, dan Tab completion bekerja seperti terminal biasa.

Keamanan: setiap baris yang di-Enter diperiksa `command_policy.classify` (best-effort, berbasis baris):
perintah terlarang dibatalkan (Ctrl+C dikirim ke shell), perintah berisiko perlu konfirmasi dulu.
"""
from __future__ import annotations

import asyncio
import codecs
import fcntl
import os
import pty
import re
import signal
import struct
import termios
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from app.core.config import settings
from app.core.logging import log
from app.security.command_policy import classify

MAX_SESSIONS_PER_USER = 4
IDLE_TIMEOUT = 20 * 60          # sesi tanpa penonton & tanpa input dibersihkan otomatis
REPLAY_CHARS = 120_000          # output terakhir disimpan untuk reconnect / "Jelaskan error"


@dataclass
class Session:
    id: str
    user_id: str
    project_id: str
    cwd: Path
    pid: int
    fd: int
    started: float = field(default_factory=time.monotonic)
    last_active: float = field(default_factory=time.monotonic)
    buffer: str = ""
    total: int = 0
    exit_code: int | None = None
    closed: bool = False
    line: str = ""
    listeners: set = field(default_factory=set)
    decoder: codecs.IncrementalDecoder = field(default_factory=lambda: codecs.getincrementaldecoder("utf-8")("replace"))

    def info(self) -> dict:
        return {"id": self.id, "project_id": self.project_id, "pid": self.pid, "alive": not self.closed, "exit_code": self.exit_code,
                "uptime_s": int(time.monotonic() - self.started)}


SESSIONS: dict[str, Session] = {}
_TOKENS = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1bO.|\x1b.?|.", re.S)


def _env(cwd: Path) -> dict:
    home = cwd.parent / ".home"
    home.mkdir(parents=True, exist_ok=True)
    return {
        "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"), "HOME": str(home), "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8",
        "TERM": "xterm-256color", "COLORTERM": "truecolor", "PYTHONUNBUFFERED": "1", "npm_config_cache": str(home / ".npm"),
        "PIP_DISABLE_PIP_VERSION_CHECK": "1", "PS1": r"\[\e[1;36m\]depai\[\e[0m\]:\[\e[1;34m\]\W\[\e[0m\]\$ ",
        "DEPAI_TERMINAL": "1",
    }


def _argv(cwd: Path) -> tuple[list[str], dict, Path]:
    if settings.sandbox_backend == "docker":
        net = "bridge" if settings.sandbox_allow_network else "none"
        return ["docker", "run", "--rm", "-it", f"--network={net}", f"--memory={settings.sandbox_memory_mb}m", "--cpus=1",
                "--pids-limit=256", "--user", "1000:1000", "--security-opt", "no-new-privileges", "-e", "TERM=xterm-256color",
                "-v", f"{cwd}:/workspace", "-w", "/workspace", settings.sandbox_docker_image, "bash", "-i"], \
            {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "TERM": "xterm-256color"}, cwd
    return ["bash", "--noprofile", "--norc", "-i"], _env(cwd), cwd


def _set_size(fd: int, rows: int, cols: int) -> None:
    rows, cols = max(5, min(int(rows), 300)), max(20, min(int(cols), 500))
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))


def _broadcast(s: Session, ev: dict) -> None:
    for q in list(s.listeners):
        try:
            q.put_nowait(ev)
        except asyncio.QueueFull:  # klien terlalu lambat → putuskan agar tidak memakan memori
            s.listeners.discard(q)


def _on_readable(s: Session) -> None:
    try:
        data = os.read(s.fd, 65536)
    except OSError:
        data = b""
    if not data:
        _finish(s)
        return
    text = s.decoder.decode(data)
    if not text:
        return
    s.total += len(text)
    s.buffer = (s.buffer + text)[-REPLAY_CHARS:]
    _broadcast(s, {"type": "out", "data": text})
    if settings.terminal_max_output and s.total > settings.terminal_max_output * 50:
        _broadcast(s, {"type": "notice", "message": "Output sesi sangat besar; sesi dihentikan untuk melindungi server."})
        close(s.id)


def _finish(s: Session) -> None:
    if s.closed:
        return
    s.closed = True
    loop = asyncio.get_event_loop()
    try:
        loop.remove_reader(s.fd)
    except Exception:
        pass
    try:
        wpid, status = os.waitpid(s.pid, os.WNOHANG)
        if wpid:
            s.exit_code = os.waitstatus_to_exitcode(status)
    except ChildProcessError:
        pass
    try:
        os.close(s.fd)
    except OSError:
        pass
    _broadcast(s, {"type": "exit", "code": s.exit_code})


async def open_session(user_id, project_id, cwd: Path, rows: int = 30, cols: int = 100) -> Session:
    mine = [x for x in SESSIONS.values() if x.user_id == str(user_id) and not x.closed]
    for old in sorted(mine, key=lambda x: x.last_active)[: max(0, len(mine) - MAX_SESSIONS_PER_USER + 1)]:
        close(old.id)
    argv, env, workdir = _argv(cwd)
    pid, fd = pty.fork()
    if pid == 0:  # pragma: no cover - proses anak
        try:
            os.chdir(str(workdir))
            import resource
            mem = settings.sandbox_memory_mb * 1024 * 1024
            for res, val in ((resource.RLIMIT_AS, mem * 4), (resource.RLIMIT_FSIZE, 512 * 1024 * 1024)):
                try:
                    resource.setrlimit(res, (val, val))
                except (ValueError, OSError):
                    pass
            os.execvpe(argv[0], argv, env)
        finally:
            os._exit(127)
    _set_size(fd, rows, cols)
    os.set_blocking(fd, False)
    s = Session(uuid.uuid4().hex, str(user_id), str(project_id), cwd, pid, fd)
    SESSIONS[s.id] = s
    asyncio.get_event_loop().add_reader(fd, _on_readable, s)
    log.info("terminal session %s dibuka (pid %s, project %s)", s.id, pid, project_id)
    return s


def get(user_id, sid: str) -> Session | None:
    s = SESSIONS.get(sid)
    return s if s and s.user_id == str(user_id) else None


def _write(s: Session, data: str) -> None:
    raw = data.encode("utf-8")
    while raw:
        try:
            n = os.write(s.fd, raw)
        except BlockingIOError:
            time.sleep(0.005)
            continue
        raw = raw[n:]


def write_input(s: Session, data: str, confirmed: bool = False) -> dict:
    """Teruskan ketikan ke PTY. Baris yang di-Enter diperiksa kebijakan keamanan."""
    if s.closed:
        return {"ok": False, "reason": "Sesi terminal sudah berakhir."}
    s.last_active = time.monotonic()
    out, lines = [], []
    for tok in _TOKENS.findall(data):
        if tok in ("\r", "\n"):
            line, s.line = s.line.strip(), ""
            if line:
                lines.append(line)
            if line and not confirmed:
                v = classify(line)
                if v.action == "block" and v.reason.startswith("Sintaks"):
                    v = None  # mis. teks bebas di REPL python/node — bukan perintah shell
                if v and v.action in ("block", "approve"):
                    if out:
                        _write(s, "".join(out))
                    _write(s, "\x15\r")  # Ctrl+U: kosongkan baris tanpa menjalankannya
                    return {"ok": False, "action": v.action, "reason": v.reason, "command": line}
        elif tok in ("\x7f", "\b"):
            s.line = s.line[:-1]
        elif tok in ("\x03", "\x15", "\x04"):
            s.line = ""
        elif len(tok) == 1 and tok >= " ":
            s.line += tok
        out.append(tok)
    if out:
        _write(s, "".join(out))
    return {"ok": True, "lines": lines}


def run_line(s: Session, command: str, confirmed: bool = False) -> dict:
    """Jalankan satu perintah dari command bar / saran AI (seolah diketik + Enter)."""
    command = command.replace("\r", "").rstrip("\n")
    if not command.strip():
        return {"ok": True}
    v = classify(command)
    if v.action == "block":
        return {"ok": False, "action": "block", "reason": v.reason, "command": command}
    if v.action == "approve" and not confirmed:
        return {"ok": False, "action": "approve", "reason": v.reason, "command": command}
    s.line = ""
    s.last_active = time.monotonic()
    _write(s, "\x15" + command + "\r")
    return {"ok": True, "action": v.action}


def resize(s: Session, rows: int, cols: int) -> None:
    if not s.closed:
        _set_size(s.fd, rows, cols)
        try:
            os.killpg(os.getpgid(s.pid), signal.SIGWINCH)
        except (ProcessLookupError, PermissionError):
            pass


def interrupt(s: Session) -> None:
    if not s.closed:
        s.line = ""
        _write(s, "\x03")


def close(sid: str) -> bool:
    s = SESSIONS.pop(sid, None)
    if not s:
        return False
    if not s.closed:
        for sig in (signal.SIGHUP, signal.SIGKILL):
            try:
                os.killpg(os.getpgid(s.pid), sig)
            except (ProcessLookupError, PermissionError):
                try:
                    os.kill(s.pid, sig)
                except ProcessLookupError:
                    pass
        _finish(s)
    try:
        os.waitpid(s.pid, os.WNOHANG)
    except ChildProcessError:
        pass
    return True


def reap_idle() -> int:
    now, n = time.monotonic(), 0
    for s in list(SESSIONS.values()):
        too_old = now - s.started > max(settings.terminal_timeout, 60) * 8
        if s.closed or too_old or (not s.listeners and now - s.last_active > IDLE_TIMEOUT):
            close(s.id)
            n += 1
    return n


def tail(s: Session, chars: int = 6000) -> str:
    clean = re.sub(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07]*(\x07|\x1b\\)|\r", "", s.buffer[-chars * 2:])
    return clean[-chars:]
