import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { AnimatePresence, motion } from "framer-motion";
import {
  ArrowRight, BookOpen, Brain, Check, ChevronDown, Code2, Copy, Download, FolderGit2, Github,
  Image as ImageIcon, LayoutTemplate, LogIn, Menu, MessageSquare, Phone, Send, Sparkles, SquareTerminal, X, Gauge,
} from "lucide-react";
import { Logo, Wordmark } from "../components/Logo";
import { LINKS } from "../services/links";

const FEATURES = [
  { icon: MessageSquare, title: "Chat AI multi-model", text: "Satu tempat untuk banyak model AI lewat OpenRouter. Mode hemat kredit memakai model gratis lebih dulu." },
  { icon: Phone, title: "Telepon suara", text: "Bicara langsung dengan DEPAI. Suara perempuan yang natural, bisa pilih karakter suara." },
  { icon: Brain, title: "DEPAI Memory", text: "Mengingat preferensi dan konteks proyekmu, jadi kamu tidak perlu menjelaskan ulang." },
  { icon: SquareTerminal, title: "Terminal real-time", text: "Shell sungguhan di server, bukan simulasi. Jalankan perintah, install paket, lihat output langsung." },
  { icon: LayoutTemplate, title: "DEPAI Studio", text: "Bangun website, bot Telegram/WhatsApp, REST API, atau aplikasi lengkap dari satu deskripsi." },
  { icon: Code2, title: "Playground & Code Studio", text: "Editor dengan preview langsung, perbaikan bug, refactor, test, dan eksekusi kode di sandbox." },
  { icon: Github, title: "Integrasi GitHub", text: "Buka repo, edit file, commit & push, serta analisis kode dengan AI." },
  { icon: ImageIcon, title: "Generate gambar", text: "Buat gambar dari teks langsung di chat, tetap jalan walau kredit AI sedang habis." },
  { icon: Gauge, title: "Statistik pemakaian", text: "Pantau saldo, token, dan biaya per permintaan langsung dari OpenRouter." },
];

const STEPS = [
  { n: "1", title: "Buat akun", text: "Daftar gratis dengan email, lalu masuk ke DEPAI." },
  { n: "2", title: "Simpan API key", text: "Tempel API key OpenRouter di Settings. Key disimpan terenkripsi di server." },
  { n: "3", title: "Mulai berkarya", text: "Chat, telepon, bangun proyek, atau pakai terminal. Semua dari satu platform." },
];

const PROVIDERS = ["ChatGPT", "Claude", "Gemini", "DeepSeek", "OpenRouter", "Groq", "Mistral", "Grok"];

const PHP_SAMPLE = `<?php
require 'DepaiApi.php';

// API key dari AI mana saja — ChatGPT, Claude, Gemini, DeepSeek...
$api = new DepaiApi('API_KEY_AI_KAMU');
$api->session = 'user-123';

$api->remember('Nama pengguna Bos');
$res = $api->chat('Halo, siapa namaku?');
echo $res->reply;

// cURL: POST https://depai-v2.vercel.app/api/v1/chat`;

const FAQ = [
  { q: "Apakah DEPAI gratis?", a: "Akun DEPAI gratis. Biaya AI mengikuti API key OpenRouter milikmu, dan mode hemat kredit memprioritaskan model gratis." },
  { q: "API key saya aman?", a: "API key disimpan terenkripsi di server dan tidak pernah dikirim ke browser setelah disimpan." },
  { q: "Apa itu DEPAI PHP SDK?", a: "Kode PHP khusus DEPAI untuk dipasang di website/hosting kamu sendiri. Bisa memakai API key ChatGPT, Claude, Gemini, DeepSeek, OpenRouter, Groq, Mistral, atau xAI." },
  { q: "Bagaimana memakai DEPAI API?", a: "Kirim POST ke https://depai-v2.vercel.app/api/v1/chat dengan header X-API-Key berisi API key AI milikmu dan body {\"message\": \"Halo\"}. Contoh cURL dan PHP lengkap ada di dokumentasi." },
  { q: "Bagaimana cara pakai PHP SDK tanpa ribet?", a: "Download depai-php-sdk.zip, ekstrak, upload folder php-sdk ke hosting (atau jalankan php -S localhost:8080), lalu buka index.php di browser dan tempel API key AI kamu. Langsung jadi AI chat milikmu sendiri tanpa menulis kode." },
  { q: "Butuh Composer untuk PHP SDK?", a: "Tidak. Cukup PHP 7.4+ dengan ekstensi curl. Sudah termasuk halaman chat, REST API, dan chat terminal." },
];

// Animasi scroll permanen: muncul setiap kali elemen masuk layar (scroll ke bawah
// maupun ke atas) dan disembunyikan lagi saat keluar, sehingga bisa diputar ulang.
const makeFade = (root) => ({
  initial: { opacity: 0, y: 28 },
  whileInView: { opacity: 1, y: 0 },
  viewport: { once: false, amount: 0.15, root },
  transition: { duration: 0.5, ease: "easeOut" },
});

function Nav() {
  const [open, setOpen] = useState(false);
  const links = [["#fitur", "Fitur"], ["#cara", "Cara kerja"], ["#php", "PHP SDK"], ["#faq", "FAQ"]];
  return (
    <header className="sticky top-0 z-30 border-b border-line/70 bg-bg/80 backdrop-blur">
      <div className="max-w-6xl mx-auto px-4 h-16 flex items-center gap-6">
        <Link to="/" aria-label="DEPAI beranda"><Wordmark /></Link>
        <nav className="hidden md:flex items-center gap-1 text-sm">
          {links.map(([h, t]) => <a key={h} href={h} className="px-3 h-9 inline-flex items-center rounded-lg text-mute hover:text-ink hover:bg-panel">{t}</a>)}
          <Link to="/docs" className="px-3 h-9 inline-flex items-center rounded-lg text-mute hover:text-ink hover:bg-panel">Dokumentasi</Link>
        </nav>
        <div className="ml-auto hidden md:flex items-center gap-2">
          <Link to="/login" className="btn-ghost">Masuk</Link>
          <Link to="/register" className="btn-primary">Daftar gratis</Link>
        </div>
        <button className="icon-btn ml-auto md:hidden" onClick={() => setOpen((o) => !o)} aria-label="Menu">{open ? <X size={20} /> : <Menu size={20} />}</button>
      </div>
      {open && (
        <div className="md:hidden border-t border-line bg-bg px-4 py-3 flex flex-col gap-1">
          {links.map(([h, t]) => <a key={h} href={h} onClick={() => setOpen(false)} className="h-10 px-2 flex items-center rounded-lg hover:bg-panel">{t}</a>)}
          <Link to="/docs" className="h-10 px-2 flex items-center rounded-lg hover:bg-panel">Dokumentasi</Link>
          <div className="grid grid-cols-2 gap-2 pt-2">
            <Link to="/login" className="btn-outline h-10">Masuk</Link>
            <Link to="/register" className="btn-primary h-10">Daftar</Link>
          </div>
        </div>
      )}
    </header>
  );
}

// Skrip percakapan demo di hero. Pesan user diketik di kolom input lalu dikirim,
// balasan DEPAI muncul huruf demi huruf (seperti streaming). Diputar berulang.
const DEMO_CHATS = [
  [
    { from: "user", text: "Apakah DEPAI AI tanpa sensor?" },
    { from: "ai", text: "Tidak. DEPAI AI tetap punya batas keamanan supaya aman dipakai semua orang. Tapi soal ngoding, belajar, dan berkarya, aku siap bantu sepenuhnya." },
  ],
  [
    { from: "user", text: "Ingat ya, proyekku toko kopi pakai Laravel." },
    { from: "ai", text: "Oke, sudah aku simpan di Memory. Mau aku buatkan halaman menu kopinya sekarang?" },
    { from: "user", text: "Boleh, sekalian jalankan migrasinya." },
    { from: "term", lines: ["$ php artisan migrate", "INFO  Running migrations.", "2026_12_03_create_menus_table .... DONE"] },
  ],
  [
    { from: "user", text: "Bisa pasang DEPAI di website PHP aku?" },
    { from: "ai", text: "Bisa banget. Download depai-php-sdk.zip, upload ke hosting, lalu tempel API key AI kamu. AI milikmu langsung jalan tanpa ribet." },
  ],
];

const wait = (ms) => new Promise((r) => setTimeout(r, ms));

function ChatPreview() {
  const [msgs, setMsgs] = useState([]);      // pesan yang sudah tampil
  const [draft, setDraft] = useState("");    // teks yang sedang diketik user di input
  const [thinking, setThinking] = useState(false);
  const bodyRef = useRef(null);

  useEffect(() => {
    let alive = true;
    const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    const run = async () => {
      let c = 0;
      while (alive) {
        const chat = DEMO_CHATS[c % DEMO_CHATS.length];
        setMsgs([]); setDraft(""); setThinking(false);
        await wait(500);
        for (const m of chat) {
          if (!alive) return;
          if (m.from === "user") {
            if (!reduce) for (let i = 1; i <= m.text.length && alive; i++) { setDraft(m.text.slice(0, i)); await wait(38 + Math.random() * 45); }
            await wait(350);
            setDraft("");
            setMsgs((p) => [...p, { from: "user", text: m.text, done: true }]);
            await wait(450);
          } else if (m.from === "ai") {
            setThinking(true); await wait(reduce ? 200 : 900); setThinking(false);
            setMsgs((p) => [...p, { from: "ai", text: "", done: false }]);
            const words = m.text.split(/(\s+)/);
            let out = "";
            for (const w of words) {
              if (!alive) return;
              out += w;
              const t = out;
              setMsgs((p) => p.map((x, i) => (i === p.length - 1 ? { ...x, text: t } : x)));
              if (!reduce && w.trim()) await wait(55 + Math.random() * 70);
            }
            setMsgs((p) => p.map((x, i) => (i === p.length - 1 ? { ...x, done: true } : x)));
            await wait(700);
          } else {
            setThinking(true); await wait(700); setThinking(false);
            setMsgs((p) => [...p, { from: "term", lines: [], done: false }]);
            for (let i = 0; i < m.lines.length && alive; i++) {
              const l = m.lines.slice(0, i + 1);
              setMsgs((p) => p.map((x, j) => (j === p.length - 1 ? { ...x, lines: l } : x)));
              await wait(reduce ? 50 : 650);
            }
            setMsgs((p) => p.map((x, j) => (j === p.length - 1 ? { ...x, done: true } : x)));
          }
        }
        await wait(3200);
        c++;
      }
    };
    run();
    return () => { alive = false; };
  }, []);

  useEffect(() => { const el = bodyRef.current; if (el) el.scrollTop = el.scrollHeight; }, [msgs, thinking]);

  return (
    <div className="card w-full max-w-md shadow-composer overflow-hidden">
      <div className="flex items-center gap-2.5 px-4 h-14 border-b border-line">
        <Logo className="h-8 w-8" />
        <div className="leading-tight">
          <div className="text-sm font-semibold">DEPAI V2</div>
          <div className="text-[11px] text-mute">{thinking ? "sedang mengetik…" : draft ? "kamu sedang mengetik…" : "Asisten AI kamu"}</div>
        </div>
        <span className="chip ml-auto h-6"><span className="h-1.5 w-1.5 rounded-full bg-accent animate-pulse" />online</span>
      </div>

      <div ref={bodyRef} className="h-[280px] sm:h-[320px] overflow-hidden px-4 py-4 space-y-3 text-sm flex flex-col">
        <div className="mt-auto" />
        <AnimatePresence initial={false}>
          {msgs.map((m, i) => (
            <motion.div key={i} layout initial={{ opacity: 0, y: 10, scale: 0.98 }} animate={{ opacity: 1, y: 0, scale: 1 }} transition={{ duration: 0.25 }}
              className={m.from === "user" ? "ml-auto max-w-[85%]" : m.from === "ai" ? "max-w-[90%]" : "w-full"}>
              {m.from === "user" && <div className="rounded-2xl rounded-br-md bg-accent-soft px-3.5 py-2 leading-relaxed">{m.text}</div>}
              {m.from === "ai" && (
                <div className="flex items-end gap-2">
                  <Logo className="h-6 w-6 shrink-0" />
                  <div className={`rounded-2xl rounded-bl-md bg-panel px-3.5 py-2 leading-relaxed ${m.done ? "" : "caret-thin"}`}>{m.text}</div>
                </div>
              )}
              {m.from === "term" && (
                <div className="rounded-xl border border-line bg-bg font-mono text-[11.5px] sm:text-[12px] leading-relaxed p-3 overflow-x-auto">
                  {m.lines.map((l, j) => <div key={j} className={j === 0 ? "text-mute" : j === 1 ? "text-accent" : ""}>{l}</div>)}
                </div>
              )}
            </motion.div>
          ))}
          {thinking && (
            <motion.div key="thinking" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} className="flex items-end gap-2">
              <Logo className="h-6 w-6 shrink-0" />
              <div className="rounded-2xl rounded-bl-md bg-panel px-3.5 py-3"><span className="thinking-dots"><i /><i /><i /></span></div>
            </motion.div>
          )}
        </AnimatePresence>
      </div>

      <div className="border-t border-line p-3">
        <div className="flex items-center gap-2 rounded-xl border border-line bg-bg px-3 h-11">
          <span className={`flex-1 min-w-0 truncate text-sm ${draft ? "text-ink caret-thin" : "text-mute"}`}>{draft || "Tanya apa saja ke DEPAI…"}</span>
          <span className={`h-8 w-8 rounded-lg grid place-items-center transition-colors ${draft ? "bg-accent text-white" : "bg-panel text-mute"}`}><Send size={15} /></span>
        </div>
      </div>
    </div>
  );
}

export default function LandingPage() {
  const [copied, setCopied] = useState(false);
  const scrollRef = useRef(null);
  const fade = makeFade(scrollRef);
  const copy = () => { navigator.clipboard?.writeText(PHP_SAMPLE); setCopied(true); setTimeout(() => setCopied(false), 1500); };
  return (
    <div ref={scrollRef} className="h-full overflow-y-auto scroll-smooth">
      <Nav />

      <section className="relative overflow-hidden">
        <div aria-hidden className="pointer-events-none absolute inset-0 bg-[radial-gradient(60%_50%_at_70%_20%,rgb(var(--accent)/0.12),transparent)]" />
        <div className="relative max-w-6xl mx-auto px-4 pt-12 pb-16 md:pt-24 md:pb-28 grid md:grid-cols-[1.1fr_1fr] gap-10 md:gap-12 items-center">
          <motion.div {...fade} className="text-center md:text-left">
            <span className="chip"><Sparkles size={13} className="text-accent" /> Satu platform, banyak model AI</span>
            <h1 className="mt-6 text-[2.6rem] leading-[1.08] sm:text-6xl lg:text-7xl font-semibold tracking-[-0.035em]">
              {[
                ["Your", "Intelligence."],
                ["Your", "Creation."],
              ].map(([a, b], i) => (
                <motion.span key={b} className="block" initial={{ opacity: 0, y: 18 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: false, root: scrollRef }} transition={{ duration: 0.55, delay: 0.1 + i * 0.12, ease: "easeOut" }}>
                  <span className="text-mute/80 font-medium">{a} </span>{b}
                </motion.span>
              ))}
              <motion.span className="inline-block" initial={{ opacity: 0, y: 18 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: false, root: scrollRef }} transition={{ duration: 0.55, delay: 0.34, ease: "easeOut" }}>
                <span className="text-mute/80 font-medium">Your </span>
                <span className="relative inline-block">
                <span className="bg-gradient-to-r from-accent via-emerald-400 to-sky-500 bg-clip-text text-transparent">DEPAI.</span>
                <svg aria-hidden viewBox="0 0 300 14" preserveAspectRatio="none" className="absolute -bottom-2 left-0 w-full h-3 text-accent/60">
                  <motion.path d="M2 9 C 80 2, 200 2, 298 8" fill="none" stroke="currentColor" strokeWidth="4" strokeLinecap="round"
                    initial={{ pathLength: 0 }} whileInView={{ pathLength: 1 }} viewport={{ once: false, root: scrollRef }} transition={{ duration: 0.8, delay: 0.7, ease: "easeInOut" }} />
                </svg>
                </span>
              </motion.span>
            </h1>
            <p className="mt-7 text-base sm:text-lg text-mute max-w-xl mx-auto md:mx-0 leading-relaxed">
              Kecerdasanmu, karyamu, dalam satu asisten AI. Chat, telepon suara, bangun proyek, dan jalankan kode sungguhan — DEPAI mengingat preferensimu dan tetap hemat kredit.
            </p>
            <div className="mt-8 grid grid-cols-2 sm:flex sm:flex-wrap gap-3 justify-center md:justify-start">
              <Link to="/register" className="btn-accent h-11 px-5 text-[15px] col-span-2 sm:col-span-1">Daftar gratis <ArrowRight size={17} /></Link>
              <Link to="/login" className="btn-primary h-11 px-5 text-[15px]"><LogIn size={17} /> Masuk</Link>
              <Link to="/docs" className="btn-outline h-11 px-5 text-[15px]"><BookOpen size={17} /> Dokumentasi</Link>
            </div>
            <div className="mt-8 flex flex-wrap justify-center md:justify-start gap-x-5 gap-y-2 text-sm text-mute">
              {["Tanpa simulasi", "API key terenkripsi", "Bahasa Indonesia"].map((t) => <span key={t} className="inline-flex items-center gap-1.5"><Check size={15} className="text-accent" />{t}</span>)}
            </div>
          </motion.div>
          <motion.div {...fade} transition={{ duration: 0.6, delay: 0.1, ease: "easeOut" }} className="flex justify-center md:justify-end">
            <ChatPreview />
          </motion.div>
        </div>
      </section>

      <section id="fitur" className="border-t border-line bg-panel/40 scroll-mt-16">
        <div className="max-w-6xl mx-auto px-4 py-20">
          <motion.div {...fade} className="max-w-2xl">
            <h2 className="text-3xl sm:text-4xl font-semibold tracking-tight">Semua yang kamu butuhkan</h2>
            <p className="mt-3 text-mute">Dari obrolan ringan sampai proyek lengkap yang benar-benar berjalan di server.</p>
          </motion.div>
          <div className="mt-10 grid sm:grid-cols-2 lg:grid-cols-3 gap-4">
            {FEATURES.map((f, i) => (
              <motion.div key={f.title} {...fade} transition={{ duration: 0.45, delay: (i % 3) * 0.08, ease: "easeOut" }} className="card p-5 hover:border-accent/40 transition-colors">
                <div className="h-10 w-10 rounded-lg bg-accent-soft text-accent grid place-items-center"><f.icon size={19} /></div>
                <h3 className="mt-4 font-semibold">{f.title}</h3>
                <p className="mt-1.5 text-sm text-mute leading-relaxed">{f.text}</p>
              </motion.div>
            ))}
          </div>
        </div>
      </section>

      <section id="cara" className="border-t border-line scroll-mt-16">
        <div className="max-w-6xl mx-auto px-4 py-20">
          <motion.h2 {...fade} className="text-3xl sm:text-4xl font-semibold tracking-tight">Mulai dalam 3 langkah</motion.h2>
          <div className="mt-10 grid md:grid-cols-3 gap-4">
            {STEPS.map((s, i) => (
              <motion.div key={s.n} {...fade} transition={{ duration: 0.45, delay: i * 0.08, ease: "easeOut" }} className="card p-6">
                <div className="h-9 w-9 rounded-full bg-ink text-bg grid place-items-center font-semibold">{s.n}</div>
                <h3 className="mt-4 font-semibold text-lg">{s.title}</h3>
                <p className="mt-1.5 text-sm text-mute">{s.text}</p>
              </motion.div>
            ))}
          </div>
        </div>
      </section>

      <section id="php" className="border-t border-line bg-panel/40 scroll-mt-16">
        <div className="max-w-6xl mx-auto px-4 py-20 grid lg:grid-cols-2 gap-10 items-center">
          <motion.div {...fade}>
            <span className="chip"><FolderGit2 size={13} className="text-accent" /> DEPAI PHP SDK</span>
            <h2 className="mt-4 text-3xl sm:text-4xl font-semibold tracking-tight">Pasang DEPAI di website PHP kamu</h2>
            <p className="mt-3 text-mute">Panggil DEPAI API di depai-v2.vercel.app/api/v1 dari PHP atau cURL. Pakai API key AI mana pun yang kamu punya — jenis key terdeteksi otomatis. Sudah termasuk ingatan, riwayat, dan streaming.</p>
            <div className="mt-5 flex flex-wrap gap-2">
              {PROVIDERS.map((p) => <span key={p} className="chip text-ink">{p}</span>)}
            </div>
            <div className="mt-7 flex flex-wrap gap-3">
              <a href={LINKS.phpSdkDrive} target="_blank" rel="noopener noreferrer" className="btn-accent h-11 px-5"><Download size={17} /> Download depai-php-sdk.zip</a>
              <a href="/downloads/depai-php-sdk.zip" download className="btn-outline h-11 px-5"><Download size={17} /> Link cadangan</a>
              <Link to="/docs?s=php" className="btn-outline h-11 px-5"><BookOpen size={17} /> Panduan PHP</Link>
            </div>
          </motion.div>
          <motion.div {...fade} className="rounded-xl border border-line bg-[#0f1211] text-[#e6ebe8] overflow-hidden shadow-composer min-w-0">
            <div className="flex items-center gap-2 px-4 h-10 border-b border-white/10 text-xs text-white/60">
              <span className="h-2.5 w-2.5 rounded-full bg-[#ff5f57]" /><span className="h-2.5 w-2.5 rounded-full bg-[#febc2e]" /><span className="h-2.5 w-2.5 rounded-full bg-[#28c840]" />
              <span className="ml-2 font-mono">contoh-api.php</span>
              <button onClick={copy} className="ml-auto inline-flex items-center gap-1 hover:text-white">{copied ? <Check size={13} /> : <Copy size={13} />}{copied ? "Tersalin" : "Salin"}</button>
            </div>
            <pre className="p-4 text-[12.5px] leading-relaxed font-mono overflow-x-auto"><code>{PHP_SAMPLE}</code></pre>
          </motion.div>
        </div>
      </section>

      <section id="faq" className="border-t border-line scroll-mt-16">
        <div className="max-w-3xl mx-auto px-4 py-20">
          <motion.h2 {...fade} className="text-3xl sm:text-4xl font-semibold tracking-tight text-center">Pertanyaan umum</motion.h2>
          <div className="mt-10 space-y-3">
            {FAQ.map((f) => (
              <details key={f.q} className="card group px-5 py-4 [&_summary::-webkit-details-marker]:hidden">
                <summary className="flex items-center justify-between gap-4 cursor-pointer font-medium list-none">{f.q}<ChevronDown size={18} className="text-mute shrink-0 transition-transform group-open:rotate-180" /></summary>
                <p className="mt-3 text-sm text-mute leading-relaxed">{f.a}</p>
              </details>
            ))}
          </div>
        </div>
      </section>

      <section className="border-t border-line">
        <div className="max-w-6xl mx-auto px-4 py-20">
          <motion.div {...fade} className="rounded-2xl bg-ink text-bg px-6 py-12 sm:px-12 text-center">
            <Logo className="h-14 w-14 mx-auto" />
            <h2 className="mt-5 text-3xl sm:text-4xl font-semibold tracking-tight">Siap mencoba DEPAI?</h2>
            <p className="mt-3 opacity-70 max-w-xl mx-auto">Masuk sekarang dan mulai chat, telepon, atau bangun proyek pertamamu.</p>
            <div className="mt-8 flex flex-wrap justify-center gap-3">
              <Link to="/login" className="btn h-11 px-6 bg-bg text-ink hover:opacity-90"><LogIn size={17} /> Masuk</Link>
              <Link to="/docs" className="btn h-11 px-6 border border-bg/30 hover:bg-bg/10"><BookOpen size={17} /> Dokumentasi lengkap</Link>
            </div>
          </motion.div>
        </div>
      </section>

      <footer className="border-t border-line">
        <div className="max-w-6xl mx-auto px-4 py-8 flex flex-col sm:flex-row items-center gap-4 text-sm text-mute">
          <Wordmark />
          <span className="sm:ml-4">One platform. Multiple models. Limitless creativity.</span>
          <div className="sm:ml-auto flex gap-4">
            <Link to="/docs" className="hover:text-ink">Dokumentasi</Link>
            <a href={LINKS.phpSdkDrive} target="_blank" rel="noopener noreferrer" className="hover:text-ink">Download PHP SDK</a>
            <Link to="/login" className="hover:text-ink">Masuk</Link>
          </div>
        </div>
      </footer>
    </div>
  );
}
