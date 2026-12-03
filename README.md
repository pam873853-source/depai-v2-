# DEPAI AI — V2 & V2.0

> Your Intelligence. Your Creation. Your DEPAI.

DEPAI AI adalah aplikasi AI full-stack: chat multi-model lewat **satu API key OpenRouter**, **Search Mode** dengan sumber nyata, **Computer Mode** (agent yang benar-benar membaca/menulis file dan menjalankan perintah di sandbox), **ZIP Project Editor** (Original → Working Copy → Change Log → Final ZIP), autentikasi, upload file, dan database PostgreSQL (Neon).

**DEPAI AI — ONE PLATFORM. MULTIPLE MODELS. LIMITLESS CREATIVITY.**

---

## Isi

- [Fitur](#fitur)
- [Arsitektur](#arsitektur)
- [COMPUTER MODE / Agent Mode](#computer-mode--agent-mode)
- [Instalasi cepat](#instalasi-cepat)
- [Setup Neon PostgreSQL](#setup-neon-postgresql)
- [Environment variables](#environment-variables)
- [Menjalankan](#menjalankan)
- [Testing](#testing)
- [Deployment](#deployment)
- [Model & DEPAI profiles](#model--depai-profiles)
- [Keamanan](#keamanan)
- [Status jujur: yang sudah diuji & keterbatasan](#status-jujur-yang-sudah-diuji--keterbatasan)

---

## Fitur

| Area | Yang berfungsi |
|---|---|
| Auth | Register, login, logout, sesi cookie httpOnly (token di-hash SHA-256 di DB), rate-limit login, ganti password (sesi lain dicabut), hapus akun |
| Chat | Streaming SSE, markdown + tabel, syntax highlight, copy/download code block, stop, regenerate, edit prompt, retry, riwayat tersimpan, judul otomatis, rename/pin/hapus (dengan konfirmasi), cari riwayat, dikelompokkan per tanggal |
| Model | Daftar model **live** dari OpenRouter `/models`, filter per keluarga (Claude, DeepSeek, GPT, Gemini, Qwen, Llama, Mistral, lainnya), favorit, refresh |
| DEPAI V2 / V2.0 | Dua profil dengan system prompt (workflow), temperature, max token, dan batas langkah agent yang **berbeda**; base model dipilih otomatis dari model nyata yang tersedia atau ditentukan user |
| Search Mode | Ikon kaca pembesar + indikator `SEARCH MODE ACTIVE`; provider Tavily → Brave → SearXNG → OpenRouter web plugin; membaca halaman sumber; kartu sumber dengan URL asli. Jika semua provider gagal, DEPAI mengatakannya — tidak mengarang |
| Computer Mode | Ikon komputer + indikator `COMPUTER MODE ACTIVE`; agent tool-calling multi-langkah dengan 16 tool nyata; setiap eksekusi dicatat di `tool_executions`; perintah berisiko perlu persetujuan; perintah berbahaya diblokir |
| ZIP Project Editor | Upload ZIP/7z/RAR → ekstraksi aman (ZIP Slip, symlink, zip bomb, batas ukuran & jumlah file, file executable diblokir) → **Original Project** (read-only) + **Working Copy** → setiap edit masuk **Change Log** dengan diff → mode review `manual` (diff dulu, apply/reject) atau `auto` (bisa undo) → **Export Final ZIP** |
| Projects | File tree, editor CodeMirror (syntax highlight), simpan ke backend, file/folder baru, rename, hapus, upload, diff vs original, reset ke original, terminal sandbox (foreground/background + stop), chat AI per project, daftar export |
| Files | Upload multi-file (drag & drop, paste), validasi magic-byte, ekstraksi teks PDF/DOCX/XLSX/CSV/kode, preview, gambar ke model vision, import arsip sebagai project |
| Settings | Save / Test Connection / Update / Remove API key (OpenRouter, Tavily, Brave), status koneksi, default model, streaming, temperature, budget konteks, auto-summarize, usage (token, biaya, kredit OpenRouter), hapus semua riwayat |
| Konteks | Token budgeting per model + ringkasan otomatis percakapan panjang (disimpan di `conversations.summary`) |
| UI | Minimalis hitam/putih/abu + aksen hijau lembut, Dark/Light/System, sidebar collapsible + drawer mobile, composer melayang, mikrofon (Web Speech API bila browser mendukung), responsif 375px → desktop |
| Safety | System prompt menolak malware, phishing, crash script WhatsApp, DDoS, pencurian kredensial, dll; tetap membantu security defensif, CTF, scraping yang sah |

## Arsitektur

```
DEPAI/
├── backend/                   ← FastAPI (Python 3.11+)
│   ├── app/main.py            ← app, CSRF header check, error handler, serve frontend/dist
│   ├── app/core/              ← config (.env), error types, logging
│   ├── app/database/          ← db.py (psycopg async pool), migrate.py, dan
│   │   └── schema.sql         ← SATU file schema lengkap (17 tabel, index, trigger, view) — idempotent
│   ├── app/security/          ← crypto (Fernet), bcrypt, session auth, safe path, SSRF guard,
│   │                             safe archive extract, command policy (allow / approve / block)
│   ├── app/services/          ← openrouter, models, search, context, files, workspace, sandbox
│   ├── app/agents/            ← profiles.py (DEPAI V2 & V2.0), runner.py (loop agent + SSE)
│   ├── app/tools/registry.py  ← 16 tool nyata
│   ├── app/api/               ← router REST
│   └── tests/                 ← pytest (50 test) + fake OpenRouter khusus test
├── frontend/                  ← React 18 + Vite + Tailwind + CodeMirror
├── sandbox/Dockerfile         ← image untuk SANDBOX_BACKEND=docker
├── e2e/smoke_ui.py            ← smoke test UI dengan Playwright
├── Dockerfile, docker-compose.yml, render.yaml
└── .env.example
```

Alur chat: browser → `POST /api/chat/stream` (SSE) → backend memuat konteks + ringkasan → memanggil OpenRouter dengan model nyata → jika model meminta tool, backend menjalankan tool sungguhan, menyimpan hasil ke DB, mengirim event `tool_start`/`tool_end` ke UI, lalu melanjutkan loop → `done`.

**API key tidak pernah ke browser**: disimpan terenkripsi (Fernet) di `api_configurations.encrypted_key`; frontend hanya menerima `key_hint` (mis. `sk-or…a1b2`).

### Tools Computer Mode

`file_reader`, `file_writer`, `file_editor`, `file_delete`, `zip_extractor`, `zip_creator`, `code_analyzer`, `code_executor`, `terminal_executor`, `project_scanner`, `web_search`, `webpage_reader`, `api_tester`, `database_inspector`, `diff_viewer`, `project_exporter`.

Status yang ditampilkan di UI berasal dari hasil eksekusi nyata (`running`, `success`, `error`, `blocked`, `awaiting_approval`, `rejected`) — tidak ada status simulasi.

`database_inspector` hanya membaca file SQLite di dalam workspace project (read-only), bukan database DEPAI.

## COMPUTER MODE / Agent Mode

Agent otonom yang benar-benar bekerja, bukan sekadar chat: membuat & mengedit file, menjalankan terminal, meng-clone repo GitHub, lalu **commit + push ke repo yang sama** (tidak pernah membuat repo baru). Kode: `backend/app/agent.py`, endpoint di `backend/app/main.py`, UI di `frontend/src/components/ComputerMode.jsx`.

### Cara pakai (UI)

1. Login, buka **Settings → Computer Mode / Agent Mode**, lalu isi:
   - **GitHub Token**: fine-grained token dengan izin *Contents: Read and write* ke repo tujuan (atau classic token scope `repo`). Disimpan di `localStorage` browser dan tidak pernah ditampilkan lagi. Kosongkan jika server sudah punya env `GITHUB_TOKEN`.
   - **Repo URL default**: default `https://github.com/gabriel-chiang-111/DEPAI-AI`. Dipakai jika prompt tidak berisi link GitHub.
   - **Workspace path** (opsional): folder kerja di server, harus berada di dalam `AGENT_WORKSPACE_ROOT` (default `/tmp/workspace`).
2. Di halaman chat, pilih toggle **[COMPUTER MODE]** di atas input.
3. Tulis tugas, misalnya:
   - `buatkan file test-agent.txt berisi hello depai`
   - `update repo ini https://github.com/user/DEPAI-AI tambahin dark mode`
4. Panel terminal menampilkan log agent secara realtime (`[TOOL] write_file frontend/src/App.jsx`, `[OK] …`, `[ERROR] …`), diikuti daftar **files changed**, ringkasan, dan tombol **Lihat di GitHub** (link ke commit).

### Repo mana yang dikerjakan?

1. Ada link `https://github.com/...` di prompt → agent meng-clone repo itu ke `/tmp/workspace/<nama-repo>`, mengerjakan tugas di sana, lalu `git add . → commit → push` ke repo & branch yang sama.
2. Tidak ada link → memakai `repo_url` dari Settings.
3. Jika `repo_url` juga kosong → memakai `workspace_path` jika diisi. Jika tidak, server meng-clone `AGENT_DEFAULT_REPO_URL` (default repo `depai-v2-` ini).

Jika model lupa memanggil `git_commit_push` padahal ada perubahan, agent melakukan commit + push otomatis di akhir.

### Tools agent

| Tool | Fungsi |
|---|---|
| `list_files(path)` | daftar file (melewati `.git`, `node_modules`) |
| `read_file(path)` / `write_file(path, content)` | baca / tulis file di workspace |
| `run_shell(command)` | `ls`, `cat`, `npm install`, `npm run build`, `pytest`, …, dengan timeout 60 detik |
| `git_clone(repo_url, github_token)` | clone ke `/tmp/workspace/<nama-repo>`; token diisi oleh sistem, bukan oleh LLM |
| `git_commit_push(message)` | `git add . && git commit && git push` ke repo yang sama |

Loop: prompt → LLM (OpenRouter, resolusi model DEPAI yang sama dengan chat, default `depai-v2.0`) → LLM memilih tool → tool dijalankan → hasil dikirim balik ke LLM → ulangi, maksimal 20 langkah (`AGENT_MAX_STEPS`) atau sampai model menjawab tanpa tool.

### API

```http
POST /api/agent/run
Content-Type: application/json
X-DEPAI-Client: web
Accept: text/event-stream        # opsional: streaming log (atau body "stream": true)

{ "prompt": "buatkan file test-agent.txt berisi hello depai",
  "repo_url": "https://github.com/user/repo",   # opsional, wajib diawali https://github.com/
  "github_token": "…",                          # opsional, fallback env GITHUB_TOKEN
  "mode": "computer",
  "model": "depai-v2.0",                        # opsional
  "workspace_path": "/tmp/workspace/x" }        # opsional
```

- **JSON** (default): `{ run_id, status, logs: [], files_changed: [], summary, commit_url, repo_url, workspace, error }`
- **Streaming (SSE)**: event `start` → banyak `log` (`{"type":"log","line":"[TOOL] write_file …"}`) → `result` (payload sama dengan JSON) → `done`.
- `GET /api/agent/status`: status agent user (`idle` / `running`), run yang sedang berjalan beserta log-nya, 10 run terakhir, mode git (`git` CLI atau `github_api`), dan batas langkah/timeout. `GET /api/agent/status?run_id=…` mengembalikan detail satu run.

Contoh curl (setelah login, memakai cookie sesi):

```bash
curl -N -b cookies.txt -H 'X-DEPAI-Client: web' -H 'Content-Type: application/json' -H 'Accept: text/event-stream' \
  -d '{"prompt":"buatkan file test-agent.txt berisi hello depai","mode":"computer","repo_url":"https://github.com/user/repo"}' \
  https://depai-v2.vercel.app/api/agent/run
```

### Keamanan

- `run_shell` memblokir `rm -rf /` (dan `rm -rf ~`, `*`, `.`), `sudo`/`su`, `mkfs`, `fdisk`, `format`, `shutdown`/`reboot`, `mount`, fork bomb, `dd` ke device, `/etc/passwd`, `printenv`/`env`, `git push`/`git remote set-url` manual, `gh repo create`, `cd /`, `cd ~`, `$HOME`, path absolut di luar workspace, dan `../` yang keluar dari workspace. Perintah berjalan di process group sendiri dan di-kill setelah 60 detik.
- Proses terminal **tidak mewarisi** env server (`GITHUB_TOKEN`, `DATABASE_URL`, `OPENROUTER_API_KEY` tidak terlihat).
- `github_token` tidak pernah masuk ke log, output tool, prompt LLM, respons API, maupun `.git/config`. Token dikirim lewat `git -c http.extraheader` sekali pakai (mode git) atau header `Authorization` (mode GitHub API), dan setiap teks diredaksi (`ghp_…`, `github_pat_…`, `x-access-token:…` → `***`).
- `repo_url` divalidasi: wajib `https://github.com/<owner>/<repo>`.
- Endpoint butuh login. Batasi pengguna dengan `AGENT_ALLOWED_EMAILS=a@x.com,b@y.com`, atau matikan fitur dengan `AGENT_ENABLED=false`.

### Environment variables (opsional)

| Variabel | Default | Keterangan |
|---|---|---|
| `GITHUB_TOKEN` | — | token fallback jika user tidak mengisi token di Settings |
| `AGENT_WORKSPACE_ROOT` | `/tmp/workspace` | root semua workspace agent |
| `AGENT_DEFAULT_REPO_URL` | `https://github.com/pam873853-source/depai-v2-` | repo jika prompt & Settings tidak berisi repo |
| `AGENT_MAX_STEPS` | `20` | batas langkah loop |
| `AGENT_SHELL_TIMEOUT` | `60` | timeout `run_shell` (detik) |
| `AGENT_GIT_NAME` / `AGENT_GIT_EMAIL` | `DEPAI Agent` / `agent@depai.local` | identitas commit |
| `AGENT_ALLOWED_EMAILS` | — | daftar email yang boleh memakai agent |
| `AGENT_ENABLED` | `true` | `false` untuk menonaktifkan |

### Vercel

`vercel.json` tetap memakai Vercel Services (`frontend/` Vite + `backend/` FastAPI `app.main:app`). `agent.py` berada di dalam `backend/app/`, jadi otomatis ikut dalam function dan tidak butuh `includeFiles` maupun dependency baru (hanya `httpx` + stdlib). Runtime Python Vercel biasanya **tidak punya binary `git`**, sehingga agent otomatis beralih ke **mode GitHub API**: clone lewat tarball dan push lewat Git Data API (blobs → tree → commit → update ref). Mode ini **wajib GitHub token**. Workspace berada di `/tmp` (sementara per instance). Satu run dibatasi durasi maksimal function Vercel (default 300 detik). `npm install`/`npm` mungkin tidak tersedia di runtime Python Vercel. Untuk tugas berat, jalankan backend di server/Docker sendiri.

### Tes

```bash
cd backend && pytest tests/test_agent.py -q   # tanpa database & tanpa internet
```

Tes mencakup validasi URL, redaksi token, perintah yang diblokir, timeout shell, path guard, loop penuh clone → write → commit → push ke remote git lokal, auto-push, batas langkah, mode GitHub API, serta endpoint `/api/agent/run` (JSON & streaming) dan `/api/agent/status`.

## Owner / Admin, tombol Kembali & akses GitHub

- **Owner / Admin** (`/admin`, menu sidebar): login owner terpisah (username `ADMIN_USERNAME`, password disimpan di server sebagai hash bcrypt `ADMIN_PASSWORD_HASH`). Setelah login, username & password admin disimpan di **localStorage** browser (`depai-admin`) dan dikirim lewat header `X-DEPAI-Admin-User` / `X-DEPAI-Admin-Pass`; server memverifikasi dengan bcrypt (tidak butuh cookie / `ENCRYPTION_KEY`). Dibatasi 8 percobaan gagal/15 menit per IP. Panel menampilkan Base URL (https://depai-v2.vercel.app), Saluran WhatsApp, GitHub developer (https://github.com/pam873853-source), statistik pengguna/percakapan/pesan/projects, pengguna terbaru, dan run Computer Mode. API: `POST /api/admin/login`, `GET /api/admin/overview`, `GET /api/admin/links`.
- **Sidebar**: menu Owner / Admin, Saluran WhatsApp (https://whatsapp.com/channel/0029VbEbK4dHgZWWJmXFP52o), GitHub Developer.
- **Tombol Kembali** di header semua menu (Settings, Profil, Projects, Files, Models, Admin; Workspace punya tombol sendiri).
- **Akses GitHub pengguna**: saat Computer Mode diminta update project lewat link GitHub dan akun belum terhubung, DEPAI menampilkan dialog "DEPAI meminta akses GitHub" — hubungkan via OAuth (`GITHUB_CLIENT_ID`/`GITHUB_CLIENT_SECRET`) atau Personal Access Token (scope `repo`). Token divalidasi ke `api.github.com/user`, disimpan terenkripsi (`api_configurations`, provider `github`), tidak pernah dikirim balik ke browser, dan otomatis dipakai agent. API: `GET /api/github/status`, `PUT/DELETE /api/github/token`, `GET /api/github/oauth/start|callback`. Bisa juga dikelola di Settings → Computer Mode → Akun GitHub.

## Hemat kredit, DEPAI Memory & Terminal AI

- **Gambar tanpa kredit** — saat CREDIT_SAVER aktif, DEPAI membuat gambar lewat mesin gratis Pollinations (model Flux) lebih dulu; OpenRouter hanya dipakai bila mesin gratis gagal. Tanpa key ada batas 1 gambar / ±45 detik per IP server (DEPAI otomatis antre & menunggu) dan watermark kecil; isi `POLLINATIONS_API_KEY` (gratis) untuk menghilangkannya. Pengguna tanpa API key OpenRouter pun tetap bisa membuat gambar.
- **Chat sangat hemat** — riwayat yang dikirim ulang dibatasi ±2.000 token, pesan lama yang panjang dipotong, ringkasan otomatis lebih sering, DEPAI V2 tanpa reasoning panjang, batas jawaban 1.200/3.200 token, dan instruksi "jawab padat". Ingatan tetap utuh lewat ringkasan percakapan + DEPAI Memory.
- **DEPAI Memory** (`/memory`, API `/api/memory`) — DEPAI mengingat preferensi, fakta, instruksi, dan konteks proyek pengguna lintas chat. Ketik `ingat bahwa …` / `lupakan …` di chat (langsung disimpan, 0 kredit), atau biarkan DEPAI belajar otomatis di latar belakang memakai model gratis (hanya bila pesan memang berisi info pribadi/proyek; data rahasia seperti password/API key tidak disimpan). Memori bisa dilihat, diubah, dipin, dihapus, dan dimatikan.
- **Terminal AI real-time** (`/terminal` dan tab Terminal di project, API `/api/terminal`) — shell `bash` sungguhan di dalam PTY (atau container bila `SANDBOX_BACKEND=docker`), output mengalir langsung lewat SSE, ketikan diteruskan apa adanya (cd, env, Ctrl+C, Tab, REPL python/node, warna ANSI). Asisten AI membaca output nyata untuk membuat perintah atau menjelaskan error. Setiap baris dicek kebijakan keamanan: perintah berbahaya diblokir, perintah berisiko perlu konfirmasi. Butuh server yang berjalan terus (Render/Docker/VPS); di Vercel serverless sesi bisa terputus. Sesi disimpan di memori proses, jadi jalankan backend dengan 1 worker.

## Generate gambar & suara pembacaan

- **Generate gambar (DEPAI V2 & V2.0)**: tombol **Gambar** di composer (Image Mode), atau cukup ketik "buatkan gambar …", "bikin logo …", "generate image …" di Chat Mode. Backend memanggil OpenRouter Images API (`POST /api/v1/images`). Model otomatis: DEPAI V2 → `google/gemini-2.5-flash-image`, DEPAI V2.0 → `google/gemini-3.1-flash-image` (fallback ke model gambar lain yang tersedia; override dengan env `IMAGE_MODEL`). Rasio otomatis dari prompt (wallpaper HP → 9:16, banner → 16:9, logo → 1:1). Gambar disimpan di tabel `generated_images` (bukan /tmp, jadi aman di Vercel) dan disajikan lewat `GET /api/images/{id}` hanya untuk pemiliknya, lengkap dengan tombol Download. SVG ditolak demi keamanan. Biaya mengikuti kredit OpenRouter.
- **Suara pembacaan (TTS)**: tombol speaker di bawah jawaban membacakan jawaban dengan **suara perempuan** (Web Speech API browser; memilih suara perempuan id-ID seperti Google Bahasa Indonesia / Microsoft Gadis, bila tidak ada nada suara dinaikkan). Settings → Suara pembacaan: bacakan otomatis, pilih suara, kecepatan, tes suara. **Tidak aktif di Computer Mode.**

## Instalasi cepat

Prasyarat: **Python 3.11+**, **Node.js 20+**, database **PostgreSQL 14+** (disarankan Neon). Opsional: `unrar`/`bsdtar` untuk RAR, Docker untuk sandbox terisolasi.

```bash
# 1. Konfigurasi
cp .env.example .env
#    isi DATABASE_URL (Neon) dan ENCRYPTION_KEY:
python -c "from cryptography.fernet import Fernet;print(Fernet.generate_key().decode())"

# 2. Database (pilih salah satu)
psql "$DATABASE_URL" -f backend/app/database/schema.sql   # manual
#   atau: cd backend && python -m app.database.migrate
#   atau biarkan AUTO_MIGRATE=true (default) — backend menjalankan schema.sql saat start

# 3. Backend
cd backend
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000

# 4. Frontend (terminal lain)
cd frontend
npm install
npm run dev            # http://localhost:5173  (proxy /api → :8000)
```

Buka `http://localhost:5173`, daftar akun, lalu **Settings → OpenRouter API Key → Save API Key**. Key divalidasi langsung ke OpenRouter (`/key`) sebelum disimpan.

## Setup Neon PostgreSQL

1. Buat project di [neon.tech](https://neon.tech) → salin **connection string** (pooled) dari dashboard.
2. Pastikan diakhiri `?sslmode=require`.
3. Jalankan `psql "postgresql://...neon.tech/neondb?sslmode=require" -f backend/app/database/schema.sql` atau tempel isi file tersebut ke **SQL Editor** Neon lalu Run.
4. `backend/app/database/schema.sql` aman dijalankan berulang (`IF NOT EXISTS`, `CREATE OR REPLACE`, `DROP TRIGGER IF EXISTS`).

Tabel: `schema_migrations`, `users`, `sessions`, `login_attempts`, `user_settings`, `api_configurations`, `model_preferences`, `projects`, `conversations`, `messages`, `uploaded_files`, `project_files`, `tool_executions`, `file_changes`, `usage_logs`, `subscriptions`, `audit_logs` + view `v_usage_daily`. Ekstensi: `pgcrypto`, `citext` (keduanya tersedia di Neon).

## Environment variables

Lihat `.env.example` (semua variabel dijelaskan). Yang wajib: `DATABASE_URL`, `ENCRYPTION_KEY`. Untuk production: `APP_ENV=production`, `COOKIE_SECURE=true`, `CORS_ORIGINS` sesuai domain.

> Jika `ENCRYPTION_KEY` diganti, API key yang sudah tersimpan tidak bisa didekripsi lagi — user harus memasukkan ulang.

## Menjalankan

- **Development**: backend `uvicorn --reload` + frontend `npm run dev`.
- **Production (satu proses)**: `cd frontend && npm run build`, lalu jalankan backend; FastAPI otomatis menyajikan `frontend/dist` (SPA fallback) di port yang sama.
- **Docker**: `docker compose up --build` → `http://localhost:8000`.
- **Sandbox Docker (disarankan untuk multi-user)**: `docker build -t depai-sandbox:latest sandbox/` lalu set `SANDBOX_BACKEND=docker`. Setiap perintah berjalan di container sekali pakai (`--memory`, `--cpus=1`, `--pids-limit`, `no-new-privileges`, user non-root, hanya folder project yang di-mount).

## Testing

```bash
cd backend
pip install -r requirements-dev.txt
# butuh PostgreSQL test DB:
export TEST_DATABASE_URL=postgresql://user:pass@localhost/depai_test
pytest -q
```

Cakupan 50 test: hashing password & enkripsi key, ZIP Slip / symlink / zip bomb / executable, safe path, SSRF guard, command policy, register/login/CSRF/rate-limit, simpan & validasi key (ditolak bila invalid), daftar model, upload + validasi, import ZIP → project, edit + diff + apply/reject/revert + reset + export, terminal (blocked / butuh konfirmasi / sukses), chat streaming, regenerate, edit, Search Mode dengan sumber, agent Computer Mode multi-langkah (scan → tulis file → jalankan), alur persetujuan perintah berisiko, stop.

Test memakai `tests/fake_openrouter.py` — server tiruan **khusus test** yang meniru format API OpenRouter. Server ini tidak pernah dipakai saat aplikasi berjalan normal.

Smoke test UI (Playwright, backend + frontend build harus jalan):

```bash
pip install playwright && playwright install chromium
python e2e/smoke_ui.py          # screenshot ke /tmp/qa
```

## Deployment

- **Render / Railway / Fly.io / VPS**: gunakan `Dockerfile` (multi-stage: build frontend → runtime Python yang menyajikan API + frontend). Mount volume persisten ke `DATA_DIR` (`/data`) karena upload, workspace, dan export disimpan di disk. `render.yaml` disertakan.
- **Vercel/Netlify saja tidak cukup**: backend butuh proses yang berjalan lama (SSE, terminal sandbox, filesystem). Frontend boleh dipisah ke Vercel dengan `VITE_API_BASE=https://api-domain-kamu` + `CORS_ORIGINS` + `COOKIE_SAMESITE=none` + `COOKIE_SECURE=true`.
- Health check: `GET /api/health`.

## Model & DEPAI profiles

| Pilihan di UI | Yang terjadi |
|---|---|
| **DEPAI V2** | Profil cepat & serbaguna: prompt jawab-langsung yang ringkas, temperature 0.6, max output 4096, maks 10 langkah agent. Base model otomatis = model nyata pertama (mendukung tools) yang cocok dengan pola prioritas: Claude Haiku → GPT-mini → Gemini Flash → DeepSeek → Qwen Flash → Mistral Small → Llama 4. Bisa diganti di Explore Models |
| **DEPAI V2.0** | Profil agent lanjutan: prompt perencanaan → eksekusi → verifikasi, temperature 0.3, max output 16000, maks 25 langkah. Base model otomatis: Claude Sonnet → Claude Opus → GPT-6/GPT-5 → Gemini Pro → DeepSeek Pro → Qwen Max → Mistral Large |
| Model lain (Claude, GPT, Gemini, DeepSeek, Qwen, Llama, Mistral, …) | Dikirim apa adanya dengan ID OpenRouter asli (mis. `anthropic/claude-sonnet-…`). Jika model tidak mendukung tool calling, Computer Mode menolak dengan pesan jelas (pilih model lain) — tidak berpura-pura menjalankan tool |

Satu API key OpenRouter **tidak** berarti semua model gratis: harga per model ditampilkan di Explore Models, dan biaya/limit mengikuti saldo akun OpenRouter. Error 401/402/404/429 dari OpenRouter ditampilkan sebagai pesan ramah dengan tombol Retry.

## Keamanan

- Password bcrypt; sesi = token acak 256-bit, hanya hash-nya di DB; cookie `httpOnly`, `SameSite`, `Secure` di production.
- CSRF: semua request non-GET ke `/api` wajib header `X-DEPAI-Client: web` (tidak bisa dikirim form lintas situs) + CORS ketat.
- API key terenkripsi Fernet, tidak pernah dikirim balik, tidak disimpan di localStorage.
- Kredensial database hanya di backend (`DATABASE_URL`), tidak pernah ke frontend.
- Upload: batas ukuran, cek magic-byte, nama file disanitasi, executable (`.exe`, `.dll`, `.bat`, `.msi`, …) ditolak.
- Arsip: **tidak pernah dieksekusi otomatis**; ZIP Slip, absolute path, symlink, zip bomb (rasio & total ukuran), batas jumlah file.
- Path traversal dicegah dengan `safe_join` di semua operasi file.
- SSRF guard untuk `webpage_reader` / `api_tester` (blok IP privat/metadata cloud; localhost hanya bila diizinkan).
- Command policy: `rm -rf /`, fork bomb, `mkfs`, `shutdown`, `curl | sh`, akses `/etc/shadow`, dsb. **diblokir**; `rm`, `git push`, `pip/npm install` global, `docker`, `kill`, dll. **butuh persetujuan**.
- Error 500 tidak membocorkan stack trace (dicatat di log server).
- Audit log untuk login, simpan/hapus API key, ganti password.

## Status jujur: yang sudah diuji & keterbatasan

**Sudah diuji di lingkungan pengembangan**

- `schema.sql` dijalankan 2× berturut-turut di PostgreSQL lokal tanpa error (idempotent).
- 50 automated test backend lulus.
- Smoke test UI di Chromium (desktop 1366px & mobile 375px, light & dark): register, simpan key, chat streaming + code block + tabel, Search Mode dengan kartu sumber, upload ZIP → project, edit + simpan + diff, terminal, change log, Computer Mode agent (scan → tulis → jalankan), kartu persetujuan perintah `rm`, Explore Models, Files.
- Koneksi ke OpenRouter asli: endpoint `/models` berhasil dimuat (±470 model) dan key palsu ditolak OpenRouter dengan benar.

**Belum diuji / keterbatasan**

- **Belum ada uji chat dengan API key OpenRouter asli** (tidak tersedia saat pengembangan). Alur chat, tool calling, dan search diuji dengan server tiruan yang meniru format OpenRouter. Setelah memasukkan key asli, uji dulu dengan *Test Connection* dan satu pesan pendek.
- `Dockerfile` / `docker-compose.yml` / `render.yaml` belum di-build di lingkungan pengembangan (Docker tidak tersedia); periksa saat deploy pertama.
- Belum diuji langsung terhadap Neon (diuji di PostgreSQL 16 lokal; schema hanya memakai fitur standar + `pgcrypto`/`citext` yang didukung Neon).
- `SANDBOX_BACKEND=local` membatasi waktu, memori, jumlah proses, dan direktori kerja, tetapi **bukan isolasi penuh**. Untuk server publik multi-user, gunakan `SANDBOX_BACKEND=docker`.
- Ekstraksi RAR butuh binary `unrar` atau `bsdtar` di server (sudah ada di Dockerfile via `libarchive-tools`/`unar`).
- Search Mode tanpa key Tavily/Brave/SearXNG memakai OpenRouter web plugin yang **berbayar** per pencarian; DuckDuckGo tidak dipakai karena memblokir permintaan server.
- Input suara bergantung Web Speech API (Chrome/Edge/Safari); di Firefox tombol mikrofon disembunyikan.
- Belum ada frontend unit test (hanya smoke test Playwright); belum ada sistem pembayaran — tabel `subscriptions` disiapkan tetapi semua user memakai plan `free` tanpa pembatasan di sisi DEPAI (limit nyata mengikuti akun OpenRouter).
- Bundle frontend ±730 KB (editor CodeMirror dimuat terpisah hanya saat membuka project).

## Deploy ke Vercel (satu proyek)

Repo ini memakai **Vercel Services**: `vercel.json` di root mendefinisikan dua service dalam **satu** proyek Vercel:
- `frontend` (Vite, folder `frontend/`) melayani semua halaman.
- `backend` (FastAPI, folder `backend/`, entrypoint `app.main:app`) melayani `/api/*`.

Langkah:
1. Import repo di Vercel. Jika muncul pilihan beberapa proyek/direktori, pilih **root repo (`./`)** saja — jangan buat proyek terpisah untuk `frontend` atau `backend`.
2. Isi Environment Variables: `DATABASE_URL` (Neon, connection string *pooled*), `ENCRYPTION_KEY`, `CORS_ORIGINS` (domain Vercel Anda), `OPENROUTER_APP_URL`, `APP_ENV=production`, `COOKIE_SECURE=true`.
3. Jalankan `backend/app/database/schema.sql` sekali di Neon SQL Editor.
4. Deploy.

Keterbatasan jujur di Vercel (belum diuji di Vercel sungguhan; Vercel Services masih Beta):
- Filesystem hanya `/tmp` (otomatis dipakai bila env `VERCEL` ada) dan bersifat sementara: file upload, ZIP project, dan file hasil edit **tidak permanen**. Untuk penyimpanan permanen gunakan Render/Docker (disk `/data`) atau object storage.
- Computer Mode / eksekusi perintah tidak cocok di serverless (tanpa Docker).
- Streaming respons yang sangat panjang bisa terpotong oleh batas durasi fungsi.

## DEPAI PHP SDK

Folder [`php-sdk/`](php-sdk/) berisi kode PHP khusus DEPAI yang bisa memakai API key AI mana saja (ChatGPT, Claude, Gemini, DeepSeek, OpenRouter, Groq, Mistral, xAI) dengan deteksi otomatis. Termasuk halaman chat web, REST API, chat terminal, ingatan, dan streaming. Paket siap unduh tersedia di `/downloads/depai-php-sdk.zip` dan panduannya di halaman `/docs`.

## Suara telepon Sylvi (kloning suara berizin, opsional)

Telepon DEPAI bisa memakai suara manusia hasil kloning lewat ElevenLabs. Pakai hanya rekaman suaramu sendiri
atau orang yang sudah memberi izin — jangan suara dari video/aplikasi orang lain.

1. Buat Instant Voice Clone di ElevenLabs (Voices → Add voice → Instant Voice Clone) dari rekaman 1–3 menit
   yang jernih, gaya ngobrol santai.
2. Salin **Voice ID**-nya, lalu set env di Vercel (Project → Settings → Environment Variables):
   - `ELEVENLABS_API_KEY` — API key ElevenLabs
   - `ELEVENLABS_VOICE_ID` — opsional; default sudah `Wqclo0zByd49jo8dSPFk` (suara Sylvi)
   - opsional: `ELEVENLABS_VOICE_NAME` (default `Sylvi`), `ELEVENLABS_MODEL` (default `eleven_multilingual_v2`),
     `ELEVENLABS_STABILITY` (0.38), `ELEVENLABS_SIMILARITY` (0.85), `ELEVENLABS_STYLE` (0.35)
3. Redeploy. Suara "Sylvi" muncul paling atas di pemilih suara telepon dan otomatis jadi default.
   Bila ElevenLabs gagal / kuota habis, telepon otomatis memakai suara Seed-TTS Sylvia.
