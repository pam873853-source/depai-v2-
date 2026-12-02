import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { BookOpen, Loader2, Search } from "lucide-react";
import Markdown from "../components/Markdown";
import ChatPreview from "../components/ChatPreview";
import { api } from "../services/api";
import { LINKS } from "../services/links";

const GUIDES = [
  {
    id: "mulai", title: "Memulai", body: `
DEPAI adalah asisten AI yang berjalan di atas **OpenRouter**. Semua fitur memakai model AI sungguhan dan data kamu sendiri.

1. Daftar / masuk, lalu buka **Settings → API Key** dan simpan API key OpenRouter kamu (disimpan terenkripsi di server).
2. Pilih model di pemilih model (default **DEPAI V2**). Mode hemat kredit otomatis memakai model gratis lebih dulu dan pindah ke model lain bila kredit habis atau model sibuk.
3. Mulai chat dari halaman utama, atau pakai fitur khusus di sidebar: AI Playground, AI Code Studio, GitHub, Usage Statistics.`,
  },
  {
    id: "chat", title: "Chat & Computer Mode", body: `
- **Chat**: tanya apa saja, unggah file/gambar, dan jawab dengan suara. Opsi chat (titik tiga di header): Ganti nama, Sematkan, Hapus chat.
- **Tahu segalanya**: tanya berita terkini, kasus yang lagi viral (mis. di TikTok), harga, atau jadwal — DEPAI otomatis mencari di web dan menjawab dengan sumber [1][2], tanpa perlu menyalakan Search. Tanya sains & alam semesta (planet, tata surya, bintang, galaksi, black hole) untuk penjelasan lengkap dengan tabel dan fakta.
- **Telepon**: tombol telepon di header membuka panggilan suara — bicara langsung dan DEPAI menjawab dengan suara perempuan yang natural.
- **Computer Mode**: aktifkan toggle *Computer* di atas kolom chat. Agent bisa menjalankan perintah di sandbox, membuat/mengedit file, clone/commit/push repo GitHub, dan menelusuri web. Log setiap langkah ditampilkan realtime.`,
  },
  {
    id: "depai-studio", title: "DEPAI Studio", body: `
Tempat khusus membuat proyek lengkap dengan AI. Buka dari sidebar → [DEPAI Studio](/depai-studio).

| Jenis | Teknologi yang bisa dipilih |
|---|---|
| Website | HTML + CSS + JS, HTML + Tailwind |
| Bot Telegram | Python (python-telegram-bot), Node.js (Telegraf) |
| Bot WhatsApp | Node.js Baileys (scan QR), WhatsApp Cloud API resmi |
| REST API | Python FastAPI, Node.js Express |
| Aplikasi | Web app / PWA, Full-stack Express, Streamlit |

1. Pilih jenis dan teknologi, jelaskan kebutuhanmu, lalu klik **Bangun dengan AI**. AI menulis semua file (kode, README, \`.env.example\`) langsung ke proyek baru.
2. Di halaman proyek: edit file lalu **Simpan**, lihat **Preview** (website/aplikasi web), dan buka tab **Terminal**.
3. Bot butuh token: klik **Buat .env dari .env.example**, isi token (mis. dari @BotFather), simpan.
4. Klik perintah **install** lalu **start** untuk menjalankan proyek di sandbox server. Log proses tampil di terminal; **Hentikan** untuk mematikan.
5. Tulis perubahan di **Kembangkan dengan AI** — AI membaca semua file lalu mengubah/menambah/menghapus file yang perlu.
6. **ZIP** untuk download, **Workspace** untuk editor lengkap dengan riwayat perubahan & diff.`,
  },
  {
    id: "playground", title: "AI Playground", body: `
Editor web (HTML, CSS, JavaScript) dengan **preview langsung**. Buka dari sidebar → [AI Playground](/playground).

- Edit file di tab editor; preview diperbarui otomatis (centang *Auto*) atau klik **Jalankan**. Preview berjalan di iframe sandbox.
- Output \`console.log\`, peringatan, dan error dari preview tampil di panel **Console**.
- Tulis permintaan di panel **Asisten AI** (contoh: *buat landing page toko kopi*). AI menulis ulang file yang diperlukan langsung ke editor. **Undo AI** mengembalikan versi sebelumnya.
- Jika ada error di console, klik **Perbaiki dengan AI** — error dikirim ke AI bersama kodenya.
- **Simpan** menyimpan proyek ke akunmu (database), **Buka** menampilkan daftar playground tersimpan, **Download** menghasilkan satu file HTML mandiri.
- Tambah file baru (mis. \`about.html\`, \`data.js\`) dengan ikon file di bar tab.`,
  },
  {
    id: "studio", title: "AI Code Studio", body: `
Ruang kerja untuk satu file kode. Buka dari sidebar → [AI Code Studio](/code-studio).

| Aksi | Hasil |
|---|---|
| Jelaskan | Penjelasan alur & konsep kode |
| Perbaiki bug | Kode yang sudah diperbaiki + daftar bug |
| Refactor / Optimasi | Kode lebih bersih / cepat + diff |
| Beri komentar | Kode dengan komentar & docstring |
| Buat unit test | File test (pytest / jest, dll.) |
| Code review / Audit keamanan | Temuan dengan tingkat keparahan |
| Konversi | Kode dalam bahasa tujuan |

- Tab **Diff** menampilkan perbedaan baris; **Terapkan** menyalin hasil ke editor.
- **Jalankan** mengeksekusi Python atau JavaScript (Node.js) sungguhan di sandbox server (timeout 30 detik, stdin opsional). Bila gagal, klik **Perbaiki error dengan AI**.
- Kolom instruksi bebas bisa dipakai untuk permintaan apa pun terhadap kode.`,
  },
  {
    id: "github", title: "GitHub Integration", body: `
Buka dari sidebar → [GitHub](/github).

1. **Hubungkan akun**: lewat OAuth (bila diaktifkan admin) atau tempel *Personal Access Token* dengan scope \`repo\`. Token disimpan terenkripsi.
2. **Daftar repository** milikmu tampil otomatis (bisa dicari). Repo publik siapa pun bisa dibuka dengan mengetik \`owner/repo\`.
3. Di halaman repo: ringkasan (bahasa, commit terbaru, README), **struktur file**, pilih branch, dan buka file apa pun.
4. **Edit & Commit**: klik *Edit* pada file, ubah, tulis pesan commit, lalu **Commit & Push** — commit dibuat langsung di GitHub atas nama akunmu.
5. **Analisis AI**: AI membaca struktur, README, file konfigurasi (package.json, requirements.txt, dll.) dan file yang kamu centang, lalu menjawab pertanyaan atau memberi audit & saran.
6. **Kembangkan (Computer Mode)**: membuka chat Computer Mode dengan repo sudah disiapkan; agent dapat clone, mengubah banyak file, menjalankan test, dan push.`,
  },
  {
    id: "usage", title: "Usage Statistics", body: `
Buka dari sidebar → [Usage Statistics](/usage). Bagian **Live dari OpenRouter** diperbarui otomatis tiap 10 detik langsung dari API OpenRouter:

- **Saldo kredit** (\`/api/v1/credits\`), pemakaian **hari ini / minggu / bulan** dan limit key, serta kuota request model gratis (\`/api/v1/key\`). Periode mengikuti zona UTC seperti di OpenRouter.
- **Activity 30 hari** per hari, per model, dan per provider (\`/api/v1/activity\`) — angka sama persis dengan halaman Activity OpenRouter. Fitur ini butuh **provisioning key** OpenRouter (buat di openrouter.ai/settings/provisioning-keys lalu simpan di halaman Usage).
- **Permintaan terakhir**: biaya dan token native persis tiap permintaan dari \`/api/v1/generation\`.

Di bawahnya ada riwayat pemakaian DEPAI per fitur & model (7 / 30 / 90 hari).`,
  },
  {
    id: "memory", title: "DEPAI Memory", body: `
DEPAI bisa **mengingat preferensi dan konteks proyekmu** antar-chat. Kelola dari sidebar → [Memory](/memory).

- Ketik di chat: *ingat aku suka jawaban singkat* atau *ingat proyekku pakai Laravel 11*. DEPAI menyimpannya tanpa memakai token.
- *lupakan soal Laravel* menghapus ingatan yang cocok.
- Di halaman Memory kamu bisa menambah, mengedit, menyematkan, atau menghapus ingatan. Hanya ingatan yang relevan dengan pertanyaan yang dikirim ke AI, jadi tetap hemat token.`,
  },
  {
    id: "terminal", title: "Terminal AI", body: `
Shell **sungguhan** di sandbox server (bukan simulasi). Buka dari sidebar → [Terminal](/terminal).

- Ketik perintah apa pun (\`ls\`, \`git clone\`, \`pip install\`, \`npm run dev\`); output tampil real-time termasuk warna dan program interaktif.
- Minta AI: tulis kebutuhan di kolom AI, DEPAI mengusulkan perintah yang bisa kamu jalankan dengan satu klik.
- Sesi tetap hidup selama tab terbuka; folder kerja tersimpan per akun.`,
  },
  {
    id: "php", title: "PHP SDK & API", body: `
**DEPAI API** bisa dipanggil dari PHP, cURL, atau aplikasi apa pun lewat domain DEPAI: **\`https://depai-v2.vercel.app/api/v1\`**. API key-nya **bebas dari provider AI mana pun** — jenisnya terdeteksi otomatis.

**[Download depai-php-sdk.zip (Google Drive)](https://drive.google.com/uc?export=download&id=1BZjlCH5NYHiIpyPygA3EBKILjmazJ-ud)** · [link cadangan](/downloads/depai-php-sdk.zip) · PHP 7.4+ dengan ekstensi \`curl\`, tanpa Composer.

### Cara cepat: punya AI sendiri tanpa menulis kode

1. **Download** \`depai-php-sdk.zip\` dari link di atas, lalu **ekstrak**.
2. **Upload** folder \`php-sdk\` ke hosting kamu (mis. \`public_html/php-sdk\`). Di komputer sendiri cukup buka terminal di folder itu dan jalankan \`php -S localhost:8080\`.
3. **Buka** \`https://domain-kamu.com/php-sdk/\` (atau \`http://localhost:8080\`) di browser.
4. **Tempel API key AI** kamu (ChatGPT, Claude, Gemini, DeepSeek, OpenRouter, Groq, Mistral, atau xAI) di halaman itu. Selesai — AI chat milikmu sudah jalan.

Supaya API key tidak perlu ditempel ulang: salin \`config.example.php\` menjadi \`config.php\`, lalu isi \`'api_key' => 'API_KEY_AI_KAMU'\`.

### Pasang di website PHP kamu (3 baris)

\`\`\`php
<?php
require 'php-sdk/DepaiApi.php';
echo (new DepaiApi('API_KEY_AI_KAMU'))->ask('Halo, kenalin dirimu dong');
\`\`\`

Ingin dipakai aplikasi lain (Android, bot, JavaScript dari server)? Panggil \`php-sdk/api.php\` di hosting kamu atau langsung DEPAI API di bawah.

### Uji dengan cURL

\`\`\`bash
curl -X POST https://depai-v2.vercel.app/api/v1/chat \\
  -H "Content-Type: application/json" \\
  -H "X-API-Key: API_KEY_AI_KAMU" \\
  -d '{"message": "Halo DEPAI", "session": "user-123"}'
\`\`\`

\`X-API-Key\` diisi API key AI milikmu. Header \`X-DEPAI-Key\` atau \`Authorization: Bearer …\` juga diterima. Gaya panel (seperti API SMM) juga bisa:

\`\`\`bash
curl -X POST https://depai-v2.vercel.app/api/v1 \\
  -d "key=API_KEY_AI_KAMU" -d "action=chat" -d "message=Halo DEPAI" -d "session=user-123"
\`\`\`

Hasil:

\`\`\`json
{"ok": true, "provider": "anthropic", "provider_name": "Claude / Anthropic", "model": "claude-haiku-5-5",
 "session": "user-123", "reply": "Halo! Ada yang bisa aku bantu?",
 "usage": {"prompt_tokens": 52, "completion_tokens": 11, "total_tokens": 63}, "memory": [], "time_ms": 820}
\`\`\`

### Kode PHP (DepaiApi.php)

\`\`\`php
<?php
require 'DepaiApi.php';

$api = new DepaiApi('API_KEY_AI_KAMU');   // ChatGPT / Claude / Gemini / DeepSeek / OpenRouter / Groq / Mistral / xAI
$api->session = 'user-123';                // riwayat & ingatan per pengguna
// $api->model = 'gpt-6.1-terra';   $api->system = 'Kamu CS toko kopi yang ramah.';

try {
    $api->remember('Nama pengguna Bos');
    $res = $api->chat('Halo, siapa namaku?');
    echo $res->reply;                       // jawaban
    echo $res->usage->total_tokens;         // token terpakai

    echo $api->ask('Kasih 3 ide nama toko kopi');
    $api->stream('Ceritakan Bali', function ($t) { echo $t; flush(); });

    print_r($api->check());     // uji key ke provider
    print_r($api->models());    // daftar model milik key
    $api->reset();              // percakapan baru (ingatan tetap)
} catch (DepaiApiException $e) {
    echo "Error {$e->errorCode}: {$e->getMessage()}";
}
\`\`\`

Uji coba otomatis: \`php tes-api.php\` (cek server) atau \`php tes-api.php API_KEY_AI_KAMU\` (cek chat, streaming, ingatan). Contoh lengkap semua fitur ada di \`contoh-api.php\`.

### Endpoint

| Action (\`POST /api/v1\`) | REST | Fungsi |
|---|---|---|
| info | \`GET /api/v1\` | Info API |
| providers | \`GET /api/v1/providers\` | Provider & model default |
| detect / check / models | \`POST /api/v1/detect\` dll. | Deteksi key, uji key, daftar model |
| chat | \`POST /api/v1/chat\` | message / messages, session, provider, model, system, temperature, max_tokens, stream, memory[] |
| memory / remember / forget / memory_clear | \`POST /api/v1/memory\` dll. | Kelola ingatan per session |
| history / reset | \`POST /api/v1/reset\` dll. | Riwayat percakapan |

### Provider

| Provider | Awalan key | Model default |
|---|---|---|
| ChatGPT / OpenAI | \`sk-proj-…\` / \`sk-…\` | gpt-6-luna |
| Claude / Anthropic | \`sk-ant-…\` | claude-haiku-5-5 |
| Gemini / Google | \`AIza…\` | gemini-3.8-flash |
| DeepSeek | \`sk-\` + 32 hex | deepseek-chat |
| OpenRouter | \`sk-or-…\` | openrouter/auto |
| Groq | \`gsk_…\` | llama-3.3-70b-versatile |
| xAI (Grok) | \`xai-…\` | grok-3-mini |
| Mistral | 32 karakter | mistral-small-latest |

Kode error: \`missing_key\`, \`invalid_key\` (401), \`insufficient_credit\` (402), \`model_not_found\` (404), \`rate_limited\` (429), \`unknown_provider\`, \`provider_error\` (502).

API key tidak disimpan server DEPAI; hanya hash-nya untuk memisahkan session. Jangan menaruh API key di JavaScript/frontend — panggil dari server PHP.

Paket juga berisi \`DepaiAI.php\` (langsung ke provider tanpa lewat DEPAI), \`index.php\` (halaman chat web), dan \`api.php\` (API di hosting sendiri).`,
  },
  {
    id: "hemat", title: "Tips hemat kredit", body: `
- Biarkan **mode hemat kredit** aktif (default): model gratis dipakai lebih dulu, output dibatasi, dan riwayat chat panjang diringkas otomatis.
- Pecah permintaan besar menjadi beberapa langkah kecil.
- Di Playground, kirim instruksi spesifik — AI hanya menulis ulang file yang berubah.
- Pantau pemakaian di Usage Statistics.`,
  },
];

// Contoh percakapan beranimasi di dokumentasi (ngetik + balasan streaming).
const DOC_CHATS = {
  mulai: [
    [
      { from: "user", text: "Gimana cara mulai pakai DEPAI?" },
      { from: "ai", text: "Gampang. **Daftar**, buka **Settings → API Key**, tempel API key OpenRouter kamu, lalu langsung chat. Mode hemat kredit aktif otomatis." },
    ],
    [
      { from: "user", text: "Apakah DEPAI AI tanpa sensor?" },
      { from: "ai", text: "**Tidak.** DEPAI AI tetap punya batas keamanan supaya aman dipakai semua orang. Tapi soal ngoding, belajar, dan berkarya, aku siap bantu **sepenuhnya**." },
    ],
  ],
  php: [
    [
      { from: "user", text: "Aku mau bikin AI sendiri pakai PHP, ribet nggak?" },
      { from: "ai", text: "**Nggak ribet.** Download `depai-php-sdk.zip`, upload folder `php-sdk` ke hosting, buka di browser, lalu tempel API key AI kamu. Selesai." },
    ],
    [
      { from: "user", text: "Kalau dipasang di website aku sendiri?" },
      { from: "ai", text: "Cukup 3 baris: `require 'php-sdk/DepaiApi.php';` lalu panggil `->ask('Halo')`. Jawaban AI langsung tampil di halamanmu." },
    ],
  ],
};

const MCOLOR = { GET: "text-sky-500", POST: "text-emerald-500", PUT: "text-amber-500", PATCH: "text-violet-500", DELETE: "text-red-500" };

const FEATURE_LINK = { "depai-studio": "/depai-studio", playground: "/playground", studio: "/code-studio", github: "/github", usage: "/usage", memory: "/memory", terminal: "/terminal" };

export default function DocsPage({ isPublic = false }) {
  const [params] = useSearchParams();
  const [q, setQ] = useState("");
  const [sec, setSec] = useState(() => {
    const s = params.get("s");
    return s && (s === "api" || GUIDES.some((g) => g.id === s)) ? s : "mulai";
  });
  const [ref, setRef] = useState(null);
  const [err, setErr] = useState("");
  useEffect(() => { document.querySelector(`[data-doc="${sec}"]`)?.scrollIntoView({ block: "nearest", inline: "center" }); }, [sec]);
  useEffect(() => { api.get("/api/docs/endpoints").then(setRef).catch((e) => setErr(e.message)); }, []);

  const query = q.trim().toLowerCase();
  const guides = useMemo(() => GUIDES.filter((g) => !query || (g.title + g.body).toLowerCase().includes(query)), [query]);
  const groups = useMemo(() => (ref?.groups || []).map((g) => ({
    ...g, endpoints: g.endpoints.filter((e) => !query || `${e.method} ${e.path} ${e.summary} ${e.description} ${g.tag}`.toLowerCase().includes(query)),
  })).filter((g) => g.endpoints.length), [ref, query]);
  const count = (ref?.groups || []).reduce((a, g) => a + g.endpoints.length, 0);
  const current = query ? null : GUIDES.find((g) => g.id === sec);

  return (
    <div className={isPublic ? "" : "h-full overflow-y-auto"}>
      <div className="max-w-5xl mx-auto px-4 py-6">
        <div className="flex flex-wrap items-end justify-between gap-3 mb-5">
          <div>
            <h1 className="text-2xl font-semibold tracking-tight flex items-center gap-2"><BookOpen size={22} /> Documentation</h1>
            <p className="text-sm text-mute mt-1">Panduan fitur DEPAI dan referensi API yang dibaca langsung dari server yang sedang berjalan.</p>
          </div>
          <div className="relative w-full sm:w-72">
            <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-mute" />
            <input className="input h-9 pl-9" placeholder="Cari dokumentasi / endpoint…" value={q} onChange={(e) => setQ(e.target.value)} />
          </div>
        </div>
        <div className="grid md:grid-cols-[200px_minmax(0,1fr)] gap-6">
          <nav className={`flex md:flex-col gap-1 overflow-x-auto md:sticky self-start ${isPublic ? "md:top-20" : "md:top-0"}`}>
            {GUIDES.map((g) => (
              <button key={g.id} data-doc={g.id} onClick={() => { setQ(""); setSec(g.id); }} className={`shrink-0 text-left h-8 px-3 rounded-lg text-sm ${!query && sec === g.id ? "bg-panel text-ink" : "text-mute hover:text-ink hover:bg-panel"}`}>{g.title}</button>
            ))}
            <button data-doc="api" onClick={() => { setQ(""); setSec("api"); }} className={`shrink-0 text-left h-8 px-3 rounded-lg text-sm ${!query && sec === "api" ? "bg-panel text-ink" : "text-mute hover:text-ink hover:bg-panel"}`}>Referensi API</button>
          </nav>
          <div className="min-w-0 space-y-6">
            {query && guides.map((g) => <article key={g.id} className="card p-5"><h2 className="text-lg font-semibold mb-2">{g.title}</h2><Markdown text={g.body.trim()} /></article>)}
            {current && DOC_CHATS[current.id] && (
              <section className="card p-5 grid lg:grid-cols-[1fr_minmax(0,22rem)] gap-6 items-center bg-panel/40">
                <div>
                  <span className="chip">Contoh percakapan</span>
                  <h2 className="mt-3 text-xl font-semibold tracking-tight">{current.id === "php" ? "Punya AI sendiri tanpa ribet" : "Seperti ini rasanya ngobrol dengan DEPAI"}</h2>
                  <p className="mt-2 text-sm text-mute leading-relaxed">{current.id === "php" ? "Download SDK, upload ke hosting, tempel API key — AI kamu langsung bisa dipakai orang lain." : "Tanya apa saja dalam Bahasa Indonesia. DEPAI menjawab singkat, jelas, dan mengingat konteks proyekmu."}</p>
                  {current.id === "php" && <a href={LINKS.phpSdkDrive} target="_blank" rel="noopener noreferrer" className="btn-accent h-10 px-4 mt-4">Download depai-php-sdk.zip</a>}
                </div>
                <ChatPreview chats={DOC_CHATS[current.id]} className="justify-self-center" />
              </section>
            )}
            {current && <article className="card p-5"><h2 className="text-lg font-semibold mb-2">{current.title}</h2><Markdown text={current.body.trim()} />
              {current.id === "php"
                ? <p className="text-xs text-mute mt-4"><a className="text-accent" href={LINKS.phpSdkDrive} target="_blank" rel="noopener noreferrer">Download depai-php-sdk.zip</a> · <a className="text-accent" href="/downloads/depai-php-sdk.zip" download>link cadangan</a></p>
                : <p className="text-xs text-mute mt-4">Coba sekarang: <Link className="text-accent" to={isPublic ? "/login" : (FEATURE_LINK[current.id] || "/")}>{isPublic ? "masuk untuk membuka fitur" : "buka fitur"}</Link></p>}</article>}
            {(query || sec === "api") && (
              <section className="card p-5">
                <h2 className="text-lg font-semibold">Referensi API</h2>
                <p className="text-xs text-mute mt-1 mb-4">{ref ? `${count} endpoint terpasang · versi ${ref.version}` : ""} · Autentikasi memakai cookie sesi (login). Streaming memakai Server-Sent Events (<code>data: {"{json}"}</code>).</p>
                {err && <p className="text-sm text-red-500">{err}</p>}
                {!ref && !err && <Loader2 className="animate-spin text-mute" />}
                {groups.map((g) => (
                  <div key={g.tag} className="mb-5">
                    <h3 className="text-xs font-semibold uppercase tracking-wider text-mute mb-1.5">{g.tag}</h3>
                    <div className="divide-y divide-line border border-line rounded-lg">
                      {g.endpoints.map((e) => (
                        <div key={e.method + e.path} className="px-3 py-2 text-xs flex flex-wrap gap-x-3 gap-y-0.5">
                          <span className={`font-mono font-semibold w-12 ${MCOLOR[e.method] || ""}`}>{e.method}</span>
                          <code className="font-mono break-all">{e.path}</code>
                          <span className="text-mute w-full sm:w-auto sm:ml-auto">{e.description || e.summary}</span>
                        </div>
                      ))}
                    </div>
                  </div>
                ))}
                {ref && groups.length === 0 && <p className="text-sm text-mute">Tidak ada endpoint yang cocok.</p>}
              </section>
            )}
            {query && !guides.length && !groups.length && <p className="text-sm text-mute">Tidak ada hasil untuk “{q}”.</p>}
          </div>
        </div>
      </div>
    </div>
  );
}
