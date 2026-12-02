"""DEPAI V2 — Computer Mode / Agent Mode.

Agent otonom yang benar-benar bekerja di sebuah workspace: membaca & menulis file, menjalankan
perintah terminal, meng-clone repo GitHub, lalu commit + push ke repo yang SAMA (tidak pernah
membuat repo baru).

Alur loop:
    prompt user -> LLM (OpenRouter, provider yang sama dengan chat) -> LLM memilih tool ->
    tool dijalankan -> hasil tool dikirim balik ke LLM -> ulangi (maks 20 langkah) sampai selesai.

Keamanan:
    * semua path dibatasi di dalam workspace (tidak bisa keluar dengan ../ atau path absolut)
    * run_shell: timeout 60 detik, memblokir rm -rf /, sudo, mkfs, shutdown, dll.
    * github_token TIDAK PERNAH masuk ke log, output tool, prompt LLM, maupun .git/config
      (dikirim lewat header http.extraHeader sekali pakai / header Authorization GitHub API).
    * repo_url wajib diawali https://github.com/

Git: memakai binary `git` bila ada. Bila tidak ada (mis. runtime serverless Vercel), otomatis
memakai GitHub REST API (download tarball + Git Data API untuk commit & push).
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import io
import json
import os
import re
import shlex
import shutil
import signal
import tarfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable

import httpx

# ------------------------------------------------------------------ konfigurasi
WORKSPACE_ROOT = Path(os.getenv("AGENT_WORKSPACE_ROOT", "/tmp/workspace")).resolve()
DEFAULT_REPO_URL = os.getenv("AGENT_DEFAULT_REPO_URL", "https://github.com/pam873853-source/depai-v2-")
MAX_STEPS = int(os.getenv("AGENT_MAX_STEPS", "20"))
SHELL_TIMEOUT = int(os.getenv("AGENT_SHELL_TIMEOUT", "60"))
MAX_TOOL_OUTPUT = int(os.getenv("TOOL_OUTPUT_CHARS", "8000"))  # hemat token: output tool dipotong
MAX_READ_BYTES = 200_000
MAX_WRITE_BYTES = 2_000_000
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build", ".next", ".cache"}
GITHUB_API = os.getenv("GITHUB_API_URL", "https://api.github.com")

REPO_RE = re.compile(r"^https://github\.com/([A-Za-z0-9-]{1,39})/([A-Za-z0-9._-]{1,100}?)(?:\.git)?/?$")
REPO_IN_TEXT_RE = re.compile(r"https://github\.com/[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}")
TOKEN_PATTERNS = [
    re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"(x-access-token:)[^@\s]+"),
    re.compile(r"(?i)(authorization:\s*(?:basic|bearer|token)\s+)[A-Za-z0-9+/=._-]+"),
]

# Pola perintah yang selalu diblokir di run_shell.
BLOCKED_SHELL = [
    (r"(^|[;&|`(]\s*)sudo\b|\bsu\s+-?\w*", "sudo / su tidak diizinkan"),
    (r"\b(mkfs(\.\w+)?|fdisk|parted|shutdown|reboot|halt|poweroff|init\s+[06]|mount|umount)\b", "perintah sistem berbahaya diblokir"),
    (r"(^|[;&|]\s*)format(\s|$)", "format disk diblokir"),
    (r"\brm\s+(-[^\s]*\s+)*(--no-preserve-root\s+)?(/|/\*|~|~/|\$HOME|\.|\./|\*)(\s|$)", "menghapus root/home/seluruh workspace diblokir"),
    (r"--no-preserve-root", "--no-preserve-root diblokir"),
    (r":\(\)\s*\{.*\};\s*:", "fork bomb diblokir"),
    (r"\bdd\s+.*of=/dev/", "menulis ke device diblokir"),
    (r">\s*/dev/(sd|nvme|hd|disk)", "menulis ke device diblokir"),
    (r"\b(chmod|chown)\s+(-R\s+)?\S+\s+/(\s|$)", "mengubah izin root diblokir"),
    (r"/etc/(passwd|shadow|sudoers)|/proc/\d+/environ|/proc/self/environ", "akses file sistem sensitif diblokir"),
    (r"\b(nc|ncat|netcat|socat)\b.*\s-(e|c)\s", "reverse shell diblokir"),
    (r"\b(printenv|env)\s*($|[;&|])|\bset\s*($|[;&|])|\bexport\s+-p\b", "membaca environment server diblokir"),
    (r"\bgit\s+(push|remote\s+(add|set-url)|config\s+.*(credential|url\.|extraheader))", "gunakan tool git_commit_push untuk push (remote/credential tidak boleh diubah)"),
    (r"\bgh\s+repo\s+create\b|\bapi\.github\.com/user/repos\b", "membuat repo baru tidak diizinkan"),
    (r"(^|\s)(cd|pushd)\s+(~|/|\$HOME|-)(\s|$|[;&|])", "keluar dari workspace tidak diizinkan"),
    (r"\$\{?HOME\}?|(^|\s)~(/|\s|$)", "akses home server tidak diizinkan"),
]


class AgentError(Exception):
    pass


# ------------------------------------------------------------------ util
def redact(text: Any, secrets: list[str] | tuple[str, ...] = ()) -> str:
    """Hapus token/secret dari teks apa pun sebelum dicatat atau dikirim ke mana pun."""
    s = text if isinstance(text, str) else json.dumps(text, ensure_ascii=False, default=str)
    for sec in secrets:
        if sec and len(sec) >= 4:
            s = s.replace(sec, "***")
            b64 = base64.b64encode(f"x-access-token:{sec}".encode()).decode()
            s = s.replace(b64, "***")
    for pat in TOKEN_PATTERNS:
        s = pat.sub(lambda m: (m.group(1) if m.groups() and m.group(1) else "") + "***", s)
    return s


def parse_repo_url(url: str) -> tuple[str, str]:
    url = (url or "").strip()
    if not url.startswith("https://github.com/"):
        raise AgentError("repo_url harus diawali https://github.com/")
    m = REPO_RE.match(url)
    if not m:
        raise AgentError("Format repo_url tidak valid. Contoh: https://github.com/user/nama-repo")
    owner, name = m.group(1), m.group(2)
    if name.endswith(".git"):
        name = name[:-4]
    if name in {".", ".."}:
        raise AgentError("Nama repo tidak valid")
    return owner, name


def find_repo_in_prompt(prompt: str) -> str | None:
    for m in REPO_IN_TEXT_RE.finditer(prompt or ""):
        cand = m.group(0).rstrip(".,);:!?'\"")
        try:
            owner, name = parse_repo_url(cand)
            return f"https://github.com/{owner}/{name}"
        except AgentError:
            continue
    return None


def _clip(s: str, n: int = MAX_TOOL_OUTPUT) -> str:
    return s if len(s) <= n else s[: n // 2] + f"\n…[{len(s) - n} karakter dipotong]…\n" + s[-n // 2:]


def _sha(data: bytes) -> str:
    return hashlib.sha1(data).hexdigest()


def git_available() -> bool:
    return shutil.which("git") is not None


# ------------------------------------------------------------------ definisi tool untuk LLM
TOOL_SCHEMAS: list[dict] = [
    {"type": "function", "function": {
        "name": "list_files", "description": "Daftar file & folder di workspace (rekursif, melewati .git/node_modules).",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string", "description": "Path relatif dari root workspace. Default '.'"}}, "required": []}}},
    {"type": "function", "function": {
        "name": "read_file", "description": "Baca isi file teks di workspace.",
        "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}}},
    {"type": "function", "function": {
        "name": "write_file", "description": "Buat atau timpa file di workspace dengan isi lengkap. Folder induk dibuat otomatis.",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string"}, "content": {"type": "string", "description": "Isi file LENGKAP (bukan potongan)"}},
            "required": ["path", "content"]}}},
    {"type": "function", "function": {
        "name": "run_shell", "description": "Jalankan perintah terminal di root workspace (timeout 60 detik). Contoh: ls, cat, npm install, npm run build, python -m pytest. Tidak boleh sudo/keluar workspace/git push.",
        "parameters": {"type": "object", "properties": {"command": {"type": "string"}}, "required": ["command"]}}},
    {"type": "function", "function": {
        "name": "git_clone", "description": "Clone repo GitHub (https://github.com/...) ke /tmp/workspace/<nama-repo> lalu jadikan workspace aktif. Token GitHub diisi otomatis oleh sistem.",
        "parameters": {"type": "object", "properties": {"repo_url": {"type": "string"}}, "required": ["repo_url"]}}},
    {"type": "function", "function": {
        "name": "git_commit_push", "description": "git add . -> git commit -> git push ke repo & branch yang SAMA dengan yang di-clone. Panggil setelah semua perubahan selesai.",
        "parameters": {"type": "object", "properties": {"message": {"type": "string", "description": "Pesan commit singkat"}}, "required": ["message"]}}},
]

SYSTEM_PROMPT = """Kamu adalah DEPAI V2 dalam COMPUTER MODE — agent software engineer otonom (seperti Perplexity Computer / OpenCode).
Kamu BENAR-BENAR bekerja di sebuah workspace lewat tools: list_files, read_file, write_file, run_shell, git_clone, git_commit_push.

Aturan kerja:
1. Pahami tugas, lalu lihat struktur project (list_files) dan baca file yang relevan sebelum mengubahnya.
2. Gunakan write_file dengan isi file LENGKAP. Jangan menulis placeholder seperti "...kode lama...".
3. Gunakan run_shell untuk verifikasi bila berguna (mis. build/test). Perintah berbahaya akan diblokir.
4. Setelah perubahan selesai dan ada repo GitHub, panggil git_commit_push SEKALI dengan pesan commit yang jelas.
   Push selalu ke repo yang SAMA. JANGAN pernah membuat repo baru.
5. Jangan pernah menampilkan, meminta, atau menulis token/secret ke file.
6. Bekerja efisien & hemat token: maksimal {max_steps} langkah. Panggil beberapa tool sekaligus bila tidak saling bergantung.
   Baca hanya file yang relevan, pakai `run_shell` dengan grep/sed/head untuk melihat potongan file besar, dan jangan
   menampilkan ulang isi file di ringkasan akhir.
7. Jika tugas selesai, balas TANPA memanggil tool dengan ringkasan singkat (Bahasa Indonesia): apa yang diubah dan hasilnya.

Workspace aktif: {workspace}
Repo GitHub: {repo}
"""


# ------------------------------------------------------------------ state run (untuk GET /api/agent/status)
@dataclass
class RunState:
    run_id: str
    user_id: str
    status: str = "running"  # running | done | error
    step: int = 0
    max_steps: int = MAX_STEPS
    started_at: float = field(default_factory=time.time)
    finished_at: float | None = None
    workspace: str = ""
    repo_url: str | None = None
    prompt: str = ""
    logs: list[str] = field(default_factory=list)
    files_changed: list[str] = field(default_factory=list)
    summary: str = ""
    commit_url: str | None = None
    error: str | None = None

    def public(self, with_logs: bool = True) -> dict:
        d = {k: getattr(self, k) for k in ("run_id", "status", "step", "max_steps", "started_at", "finished_at", "workspace",
                                         "repo_url", "prompt", "files_changed", "summary", "commit_url", "error")}
        if with_logs:
            d["logs"] = self.logs[-400:]
        return d


RUNS: dict[str, RunState] = {}        # run_id -> state
USER_RUNS: dict[str, list[str]] = {}  # user_id -> [run_id…]


def runs_for(user_id: str) -> list[RunState]:
    return [RUNS[r] for r in USER_RUNS.get(str(user_id), []) if r in RUNS]


LLMFn = Callable[[list[dict], list[dict]], Awaitable[dict]]
LogFn = Callable[[str], Awaitable[None] | None]


# ------------------------------------------------------------------ Agent
class Agent:
    def __init__(self, *, llm: LLMFn, github_token: str | None = None, workspace: str | Path | None = None,
                 max_steps: int = MAX_STEPS, on_log: LogFn | None = None, auto_push: bool = True,
                 git_author: tuple[str, str] | None = None):
        self.llm = llm
        self.github_token = (github_token or os.getenv("GITHUB_TOKEN") or "").strip() or None
        self.max_steps = max(1, min(int(max_steps or MAX_STEPS), 50))
        self.on_log = on_log
        self.auto_push = auto_push
        self.git_author = git_author or (os.getenv("AGENT_GIT_NAME", "DEPAI Agent"), os.getenv("AGENT_GIT_EMAIL", "agent@depai.local"))
        self.workspace: Path = Path(workspace).resolve() if workspace else WORKSPACE_ROOT / "depai-v2-"
        self.repo: dict | None = None  # {owner, name, url, branch, base_sha, mode: git|api}
        self.snapshot: dict[str, str] = {}       # kondisi terakhir yang sudah di-push (untuk diff GitHub API)
        self.base_snapshot: dict[str, str] = {}  # kondisi awal (untuk laporan files_changed)
        self.logs: list[str] = []
        self.commit_url: str | None = None
        self.pushed = False

    # ---------------------------------------------------------- logging
    def _secrets(self) -> list[str]:
        extra = [v for k, v in os.environ.items() if k.startswith("GIT_CONFIG_VALUE_") and len(v) >= 12]
        return [s for s in (self.github_token, os.getenv("GITHUB_TOKEN"), os.getenv("GH_TOKEN"), os.getenv("OPENROUTER_API_KEY"), *extra) if s]

    async def log(self, line: str) -> None:
        line = redact(line, self._secrets())
        self.logs.append(line)
        if self.on_log:
            r = self.on_log(line)
            if asyncio.iscoroutine(r):
                await r

    # ---------------------------------------------------------- path guard
    def _path(self, rel: str | None) -> Path:
        rel = (rel or ".").strip() or "."
        p = Path(rel)
        target = (p if p.is_absolute() else self.workspace / p).resolve()
        if target != self.workspace and self.workspace not in target.parents:
            raise AgentError(f"Path di luar workspace tidak diizinkan: {rel}")
        if ".git" in target.relative_to(self.workspace).parts:
            raise AgentError("Folder .git tidak boleh diakses langsung")
        return target

    def _rel(self, p: Path) -> str:
        return str(p.relative_to(self.workspace)) or "."

    # ---------------------------------------------------------- tools: file
    async def list_files(self, path: str = ".") -> str:
        base = self._path(path)
        if not base.exists():
            raise AgentError(f"Tidak ditemukan: {path}")
        if base.is_file():
            return self._rel(base)
        out: list[str] = []
        for root, dirs, files in os.walk(base):
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
            r = Path(root)
            depth = len(r.relative_to(base).parts)
            if depth > 6:
                dirs[:] = []
                continue
            for d in dirs:
                out.append(self._rel(r / d) + "/")
            for f in sorted(files):
                out.append(self._rel(r / f))
            if len(out) > 800:
                out.append("…(dipotong, persempit path)")
                break
        return "\n".join(sorted(out)[:800]) or "(kosong)"

    async def read_file(self, path: str) -> str:
        p = self._path(path)
        if not p.is_file():
            raise AgentError(f"File tidak ditemukan: {path}")
        data = p.read_bytes()[:MAX_READ_BYTES]
        if b"\x00" in data[:4096]:
            return f"(file biner, {p.stat().st_size} byte)"
        text = data.decode("utf-8", errors="replace")
        if p.stat().st_size > MAX_READ_BYTES:
            text += f"\n…[file dipotong, total {p.stat().st_size} byte]"
        return text

    async def write_file(self, path: str, content: str) -> str:
        p = self._path(path)
        if p == self.workspace:
            raise AgentError("Path file tidak valid")
        data = (content or "").encode("utf-8")
        if len(data) > MAX_WRITE_BYTES:
            raise AgentError("File terlalu besar (maks 2 MB)")
        if redact(content, self._secrets()) != content and self.github_token and self.github_token in content:
            raise AgentError("Menulis token/secret ke file tidak diizinkan")
        existed = p.exists()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return f"{'Diperbarui' if existed else 'Dibuat'} {self._rel(p)} ({len(data)} byte)"

    # ---------------------------------------------------------- tools: shell
    def check_command(self, command: str) -> None:
        cmd = (command or "").strip()
        if not cmd:
            raise AgentError("Perintah kosong")
        if len(cmd) > 4000:
            raise AgentError("Perintah terlalu panjang")
        for pat, reason in BLOCKED_SHELL:
            if re.search(pat, cmd):
                raise AgentError(f"Diblokir: {reason}")
        try:
            tokens = shlex.split(cmd, posix=True)
        except ValueError:
            raise AgentError("Sintaks perintah tidak valid")
        for tok in tokens:
            for part in re.split(r"[=:,]", tok):
                if part.startswith("/") and part not in ("/dev/null", "/dev/stdout", "/dev/stderr"):
                    rp = Path(part).resolve()
                    if rp != self.workspace and self.workspace not in rp.parents:
                        raise AgentError(f"Diblokir: path di luar workspace ({part})")
                if ".." in Path(part).parts:
                    rp = (self.workspace / part).resolve()
                    if rp != self.workspace and self.workspace not in rp.parents:
                        raise AgentError("Diblokir: keluar dari workspace dengan ../")

    def _shell_env(self) -> dict:
        home = WORKSPACE_ROOT / ".agent-home"  # di luar folder repo agar tidak ikut ter-commit
        home.mkdir(parents=True, exist_ok=True)
        env = {
            "PATH": os.getenv("PATH", "/usr/local/bin:/usr/bin:/bin"),
            "HOME": str(home), "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8", "TERM": "dumb", "CI": "1",
            "npm_config_cache": str(WORKSPACE_ROOT / ".npm-cache"), "PIP_CACHE_DIR": str(WORKSPACE_ROOT / ".pip-cache"),
            "GIT_TERMINAL_PROMPT": "0", "PYTHONDONTWRITEBYTECODE": "1",
        }
        return env  # sengaja TIDAK mewarisi env server (token, DATABASE_URL, dsb.)

    async def _exec(self, args: list[str] | str, *, shell: bool = False, timeout: int = SHELL_TIMEOUT,
                    cwd: Path | None = None, env: dict | None = None) -> tuple[int, str]:
        cwd = cwd or self.workspace
        env = env or self._shell_env()
        if shell:
            proc = await asyncio.create_subprocess_exec("/bin/bash", "-c", args, cwd=str(cwd), env=env,
                                                        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
                                                        start_new_session=True)
        else:
            proc = await asyncio.create_subprocess_exec(*args, cwd=str(cwd), env=env, stdout=asyncio.subprocess.PIPE,
                                                        stderr=asyncio.subprocess.STDOUT, start_new_session=True)
        try:
            out, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        except asyncio.TimeoutError:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            await proc.wait()
            return 124, f"Timeout: perintah dihentikan setelah {timeout} detik"
        return proc.returncode or 0, (out or b"").decode("utf-8", errors="replace")

    async def run_shell(self, command: str) -> str:
        self.check_command(command)
        self.workspace.mkdir(parents=True, exist_ok=True)
        code, out = await self._exec(command, shell=True)
        return _clip(f"$ {command}\n{out.rstrip()}\n[exit {code}]")

    # ---------------------------------------------------------- tools: git
    def _auth_header(self) -> str | None:
        if not self.github_token:
            return None
        b64 = base64.b64encode(f"x-access-token:{self.github_token}".encode()).decode()
        return f"AUTHORIZATION: basic {b64}"

    def _git_env(self) -> dict:
        env = self._shell_env()
        env.update({"GIT_AUTHOR_NAME": self.git_author[0], "GIT_AUTHOR_EMAIL": self.git_author[1],
                    "GIT_COMMITTER_NAME": self.git_author[0], "GIT_COMMITTER_EMAIL": self.git_author[1]})
        if not self.github_token:
            # tanpa token: pakai kredensial git milik server (credential helper / GIT_CONFIG_* / proxy).
            # Hanya untuk proses git — tidak pernah diteruskan ke run_shell.
            for k, v in os.environ.items():
                if k in ("HOME", "XDG_CONFIG_HOME", "GH_TOKEN", "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY") or k.startswith("GIT_CONFIG_"):
                    env[k] = v
        return env

    async def _git(self, *args: str, cwd: Path | None = None, timeout: int = 180, auth: bool = False) -> tuple[int, str]:
        pre = ["git"]
        hdr = self._auth_header() if auth else None
        if hdr:
            pre += ["-c", f"http.https://github.com/.extraheader={hdr}"]
        return await self._exec(pre + list(args), cwd=cwd or self.workspace, timeout=timeout, env=self._git_env())

    def _gh_headers(self) -> dict:
        h = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "DEPAI-Agent"}
        if self.github_token:
            h["Authorization"] = f"Bearer {self.github_token}"
        return h

    def take_snapshot(self) -> None:
        self.snapshot = self._scan()
        self.base_snapshot = dict(self.snapshot)

    def _scan(self) -> dict[str, str]:
        res: dict[str, str] = {}
        if not self.workspace.exists():
            return res
        for root, dirs, files in os.walk(self.workspace):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
            for f in files:
                p = Path(root) / f
                if p.is_symlink() or not p.is_file():
                    continue
                try:
                    res[self._rel(p)] = _sha(p.read_bytes())
                except OSError:
                    continue
        return res

    def changed_files(self, ref: dict[str, str] | None = None) -> list[str]:
        ref = self.base_snapshot if ref is None else ref
        cur = self._scan()
        changed = [p for p, h in cur.items() if ref.get(p) != h]
        deleted = [p for p in ref if p not in cur]
        return sorted(changed) + [f"{p} (dihapus)" for p in sorted(deleted)]

    async def has_unpushed(self) -> bool:
        if not self.repo:
            return False
        if self.repo["mode"] == "git":
            _, st = await self._git("status", "--porcelain")
            if st.strip():
                return True
            code, ahead = await self._git("rev-list", "--count", f"origin/{self.repo['branch']}..HEAD")
            return code == 0 and ahead.strip() not in ("", "0")
        return bool(self.changed_files(self.snapshot))

    async def git_clone(self, repo_url: str, github_token: str | None = None) -> str:
        if github_token:
            self.github_token = github_token.strip()
        owner, name = parse_repo_url(repo_url)
        url = f"https://github.com/{owner}/{name}"
        dest = (WORKSPACE_ROOT / name).resolve()
        if WORKSPACE_ROOT not in dest.parents:
            raise AgentError("Nama repo tidak valid")
        WORKSPACE_ROOT.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            shutil.rmtree(dest)
        if git_available():
            code, out = await self._git("clone", "--depth", "50", url + ".git", str(dest), cwd=WORKSPACE_ROOT, auth=True)
            if code != 0:
                raise AgentError(f"git clone gagal: {redact(out, self._secrets())[-800:]}")
            self.workspace = dest
            _, branch = await self._git("rev-parse", "--abbrev-ref", "HEAD")
            _, sha = await self._git("rev-parse", "HEAD")
            self.repo = {"owner": owner, "name": name, "url": url, "branch": branch.strip(), "base_sha": sha.strip(), "mode": "git"}
        else:
            await self._api_clone(owner, name, dest)
        self.take_snapshot()
        return f"Clone {url} (branch {self.repo['branch']}, mode {self.repo['mode']}) ke {dest} — {len(self.snapshot)} file"

    async def _api_clone(self, owner: str, name: str, dest: Path) -> None:
        async with httpx.AsyncClient(timeout=60, follow_redirects=True) as c:
            r = await c.get(f"{GITHUB_API}/repos/{owner}/{name}", headers=self._gh_headers())
            if r.status_code != 200:
                raise AgentError(f"Repo tidak bisa diakses ({r.status_code}). Periksa URL & GitHub token.")
            branch = r.json().get("default_branch", "main")
            r = await c.get(f"{GITHUB_API}/repos/{owner}/{name}/commits/{branch}", headers=self._gh_headers())
            if r.status_code != 200:
                raise AgentError(f"Gagal membaca commit terakhir ({r.status_code})")
            base_sha = r.json()["sha"]
            r = await c.get(f"{GITHUB_API}/repos/{owner}/{name}/tarball/{base_sha}", headers=self._gh_headers())
            if r.status_code != 200:
                raise AgentError(f"Gagal mengunduh repo ({r.status_code})")
        dest.mkdir(parents=True)
        with tarfile.open(fileobj=io.BytesIO(r.content), mode="r:gz") as tar:
            for m in tar.getmembers():
                parts = Path(m.name).parts[1:]  # buang folder prefix owner-repo-sha/
                if not parts or not (m.isfile() or m.isdir()) or ".." in parts:
                    continue
                target = dest.joinpath(*parts)
                if m.isdir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                f = tar.extractfile(m)
                if f:
                    target.write_bytes(f.read())
                    if m.mode & 0o111:
                        target.chmod(0o755)
        self.workspace = dest
        self.repo = {"owner": owner, "name": name, "url": f"https://github.com/{owner}/{name}", "branch": branch,
                     "base_sha": base_sha, "mode": "api"}

    async def git_commit_push(self, message: str) -> str:
        if not self.repo:
            # workspace lokal yang sudah berupa repo git (mis. folder depai-v2- di server sendiri)
            if git_available() and (self.workspace / ".git").exists():
                code, remote = await self._git("remote", "get-url", "origin")
                if code != 0:
                    raise AgentError("Workspace tidak punya remote origin")
                owner, name = parse_repo_url(re.sub(r"^git@github\.com:", "https://github.com/", remote.strip()))
                _, branch = await self._git("rev-parse", "--abbrev-ref", "HEAD")
                self.repo = {"owner": owner, "name": name, "url": f"https://github.com/{owner}/{name}", "branch": branch.strip(),
                             "base_sha": "", "mode": "git"}
            else:
                raise AgentError("Belum ada repo GitHub. Panggil git_clone dulu.")
        message = (message or "Update oleh DEPAI Agent").strip()[:500]
        if self.repo["mode"] == "git":
            await self._git("add", "-A", ".")
            code, st = await self._git("status", "--porcelain")
            if st.strip():
                code, out = await self._git("commit", "-m", message)
                if code != 0:
                    raise AgentError(f"git commit gagal: {out[-600:]}")
            elif not await self.has_unpushed():
                return "Tidak ada perubahan untuk di-commit."
            code, out = await self._git("push", "origin", f"HEAD:{self.repo['branch']}", auth=True)
            if code != 0:
                raise AgentError(f"git push gagal: {redact(out, self._secrets())[-800:]}")
            _, sha = await self._git("rev-parse", "HEAD")
            sha = sha.strip()
        else:
            sha = await self._api_commit_push(message)
        self.commit_url = f"{self.repo['url']}/commit/{sha}"
        self.pushed = True
        self.repo["base_sha"] = sha
        return f"Commit {sha[:7]} di-push ke {self.repo['url']} (branch {self.repo['branch']}): {self.commit_url}"

    async def _api_commit_push(self, message: str) -> str:
        if not self.github_token:
            raise AgentError("GitHub token wajib untuk push via GitHub API")
        o, n, br = self.repo["owner"], self.repo["name"], self.repo["branch"]
        cur = self._scan()
        changed = [p for p, h in cur.items() if self.snapshot.get(p) != h]
        deleted = [p for p in self.snapshot if p not in cur]
        if not changed and not deleted:
            return self.repo["base_sha"]
        api = f"{GITHUB_API}/repos/{o}/{n}"
        async with httpx.AsyncClient(timeout=60) as c:
            async def call(method: str, path: str, body: dict | None = None) -> dict:
                r = await c.request(method, api + path, headers=self._gh_headers(), json=body)
                if r.status_code >= 300:
                    raise AgentError(f"GitHub API {method} {path} gagal ({r.status_code}): {redact(r.text, self._secrets())[:300]}")
                return r.json()
            base = await call("GET", f"/git/commits/{self.repo['base_sha']}")
            tree = []
            for p in changed:
                fp = self.workspace / p
                blob = await call("POST", "/git/blobs", {"content": base64.b64encode(fp.read_bytes()).decode(), "encoding": "base64"})
                tree.append({"path": p, "mode": "100755" if os.access(fp, os.X_OK) else "100644", "type": "blob", "sha": blob["sha"]})
            for p in deleted:
                tree.append({"path": p, "mode": "100644", "type": "blob", "sha": None})
            new_tree = await call("POST", "/git/trees", {"base_tree": base["tree"]["sha"], "tree": tree})
            commit = await call("POST", "/git/commits", {"message": message, "tree": new_tree["sha"], "parents": [self.repo["base_sha"]],
                                                         "author": {"name": self.git_author[0], "email": self.git_author[1]}})
            await call("PATCH", f"/git/refs/heads/{br}", {"sha": commit["sha"], "force": False})
        self.snapshot = cur
        return commit["sha"]

    # ---------------------------------------------------------- dispatcher
    async def call_tool(self, name: str, args: dict) -> str:
        fn = {"list_files": self.list_files, "read_file": self.read_file, "write_file": self.write_file,
              "run_shell": self.run_shell, "git_clone": self.git_clone, "git_commit_push": self.git_commit_push}.get(name)
        if not fn:
            raise AgentError(f"Tool tidak dikenal: {name}")
        args = {k: v for k, v in (args or {}).items() if k != "github_token"}  # token tidak pernah dari LLM
        return await fn(**args)

    @staticmethod
    def _describe(name: str, args: dict) -> str:
        if name == "run_shell":
            return f"run_shell {args.get('command', '')}"
        if name == "write_file":
            return f"write_file {args.get('path', '')} ({len(args.get('content') or '')} karakter)"
        if name == "git_commit_push":
            return f"git_commit_push \"{args.get('message', '')}\""
        if name == "git_clone":
            return f"git_clone {args.get('repo_url', '')}"
        return f"{name} {args.get('path', '.') if name in ('read_file', 'list_files') else ''}".strip()

    # ---------------------------------------------------------- loop utama
    async def run(self, prompt: str, repo_url: str | None = None, state: RunState | None = None) -> dict:
        target = find_repo_in_prompt(prompt) or (repo_url or "").strip() or None
        await self.log(f"[AGENT] Mulai — maks {self.max_steps} langkah")
        if target:
            parse_repo_url(target)
            await self.log(f"[TOOL] git_clone {target}")
            await self.log("[OK] " + await self.git_clone(target))
        else:
            self.workspace.mkdir(parents=True, exist_ok=True)
            if WORKSPACE_ROOT != self.workspace and WORKSPACE_ROOT not in self.workspace.parents and not os.getenv("AGENT_ALLOW_ANY_WORKSPACE"):
                raise AgentError(f"Workspace harus berada di dalam {WORKSPACE_ROOT}")
            self.take_snapshot()
            await self.log(f"[AGENT] Tidak ada repo GitHub — bekerja di workspace {self.workspace}")
        if state:
            state.workspace, state.repo_url = str(self.workspace), (self.repo or {}).get("url")

        messages: list[dict] = [
            {"role": "system", "content": SYSTEM_PROMPT.format(max_steps=self.max_steps, workspace=self.workspace,
                                                               repo=(self.repo or {}).get("url") or "(tidak ada — workspace lokal)")},
            {"role": "user", "content": redact(prompt, self._secrets())},
        ]
        summary = ""
        for step in range(1, self.max_steps + 1):
            if state:
                state.step = step
            await self.log(f"[STEP {step}/{self.max_steps}] Memanggil LLM…")
            msg = await self.llm(messages, TOOL_SCHEMAS)
            calls = msg.get("tool_calls") or []
            text = (msg.get("content") or "").strip() if isinstance(msg.get("content"), str) else ""
            if text and calls:
                await self.log(f"[AI] {text[:400]}")
            if not calls:
                summary = text or "Selesai."
                break
            messages.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": calls})
            for i, tc in enumerate(calls):
                fn = tc.get("function") or {}
                name = fn.get("name", "")
                try:
                    args = json.loads(fn.get("arguments") or "{}") if isinstance(fn.get("arguments"), str) else (fn.get("arguments") or {})
                except ValueError:
                    args = {}
                await self.log(f"[TOOL] {self._describe(name, args)}")
                try:
                    result = await self.call_tool(name, args)
                    await self.log("[OK] " + (result.splitlines()[0][:300] if name != "run_shell" else _clip(result, 1500)))
                except AgentError as exc:
                    result = f"ERROR: {exc}"
                    await self.log(f"[ERROR] {exc}")
                except TypeError as exc:
                    result = f"ERROR: argumen tool tidak valid ({exc})"
                    await self.log(f"[ERROR] argumen {name} tidak valid")
                messages.append({"role": "tool", "tool_call_id": tc.get("id") or f"call_{step}_{i}", "name": name,
                                 "content": redact(_clip(result), self._secrets())})
        else:
            summary = summary or f"Batas {self.max_steps} langkah tercapai sebelum agent menyatakan selesai."
            await self.log(f"[AGENT] Batas {self.max_steps} langkah tercapai")

        files_changed = self.changed_files()
        if self.auto_push and await self.has_unpushed():
            await self.log("[TOOL] git_commit_push (otomatis: ada perubahan yang belum di-push)")
            try:
                await self.log("[OK] " + await self.git_commit_push(f"DEPAI Agent: {prompt.strip().splitlines()[0][:72]}"))
            except AgentError as exc:
                await self.log(f"[ERROR] {exc}")
        if self.repo and files_changed and await self.has_unpushed():
            summary = (summary + "\n\n" if summary else "") + "PERINGATAN: perubahan BELUM ter-push ke GitHub (lihat [ERROR] di log). Periksa GitHub token & izin repo."
            await self.log("[ERROR] Perubahan belum ter-push ke GitHub")
        await self.log(f"[DONE] {len(files_changed)} file berubah" + (f" · {self.commit_url}" if self.commit_url else ""))
        return {"logs": self.logs, "files_changed": files_changed, "summary": redact(summary, self._secrets()),
                "commit_url": self.commit_url, "workspace": str(self.workspace), "repo_url": (self.repo or {}).get("url")}
