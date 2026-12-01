# DEPAI AI — V2 & V2.0

> Your Intelligence. Your Creation. Your DEPAI.

DEPAI AI adalah aplikasi AI full-stack: chat multi-model lewat **satu API key OpenRouter**, **Search Mode** dengan sumber nyata, **Computer Mode** (agent yang benar-benar membaca/menulis file dan menjalankan perintah di sandbox), **ZIP Project Editor** (Original → Working Copy → Change Log → Final ZIP), autentikasi, upload file, dan database PostgreSQL (Neon).

**DEPAI AI — ONE PLATFORM. MULTIPLE MODELS. LIMITLESS CREATIVITY.**

---

## Isi

- [Fitur](#fitur)
- [Arsitektur](#arsitektur)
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
