import { useEffect, useRef, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { Send } from "lucide-react";
import { Logo } from "./Logo";

// Preview chat beranimasi (landing page & dokumentasi).
// Pesan user diketik huruf demi huruf di kolom input lalu dikirim; balasan DEPAI
// muncul "sedang mengetik…" lalu ditulis kata demi kata. Diputar berulang.
// Format teks: **tebal** dan `kode` didukung.
export const LANDING_CHATS = [
  [
    { from: "user", text: "Apakah DEPAI AI tanpa sensor?" },
    { from: "ai", text: "**Tidak.** DEPAI AI tetap punya batas keamanan supaya aman dipakai semua orang. Tapi soal ngoding, belajar, dan berkarya, aku siap bantu **sepenuhnya**." },
  ],
  [
    { from: "user", text: "Ingat ya, proyekku toko kopi pakai Laravel." },
    { from: "ai", text: "Oke, sudah aku simpan di **Memory**. Mau aku buatkan halaman menu kopinya sekarang?" },
    { from: "user", text: "Boleh, sekalian jalankan migrasinya." },
    { from: "term", lines: ["$ php artisan migrate", "INFO  Running migrations.", "2026_12_03_create_menus_table .... DONE"] },
  ],
  [
    { from: "user", text: "Bisa pasang DEPAI di website PHP aku?" },
    { from: "ai", text: "**Bisa banget.** Download `depai-php-sdk.zip`, upload ke hosting, lalu tempel API key AI kamu. AI milikmu langsung jalan tanpa ribet." },
  ],
];

const wait = (ms) => new Promise((r) => setTimeout(r, ms));

// Render **tebal** dan `kode`. Penanda yang belum tertutup (saat streaming) disembunyikan.
function RichText({ text }) {
  const parts = text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
  return parts.map((p, i) => {
    if (/^\*\*[^*]+\*\*$/.test(p)) return <strong key={i} className="font-semibold text-ink">{p.slice(2, -2)}</strong>;
    if (/^`[^`]+`$/.test(p)) return <code key={i} className="font-mono whitespace-nowrap text-[0.84em] px-1.5 py-0.5 rounded-md bg-bg border border-line text-accent">{p.slice(1, -1)}</code>;
    return <span key={i}>{p.replace(/\*\*|`/g, "")}</span>;
  });
}

export default function ChatPreview({ chats = LANDING_CHATS, title = "DEPAI V2", subtitle = "Asisten AI kamu", placeholder = "Tanya apa saja ke DEPAI…", className = "" }) {
  const [msgs, setMsgs] = useState([]);
  const [draft, setDraft] = useState("");
  const [thinking, setThinking] = useState(false);
  const bodyRef = useRef(null);

  useEffect(() => {
    let alive = true;
    const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    const setLast = (fn) => setMsgs((p) => p.map((x, i) => (i === p.length - 1 ? fn(x) : x)));
    (async () => {
      for (let c = 0; alive; c++) {
        const chat = chats[c % chats.length];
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
            let out = "";
            for (const w of m.text.split(/(\s+)/)) {
              if (!alive) return;
              out += w; const t = out;
              setLast((x) => ({ ...x, text: t }));
              if (!reduce && w.trim()) await wait(55 + Math.random() * 70);
            }
            setLast((x) => ({ ...x, done: true }));
            await wait(700);
          } else {
            setThinking(true); await wait(700); setThinking(false);
            setMsgs((p) => [...p, { from: "term", lines: [], done: false }]);
            for (let i = 0; i < m.lines.length && alive; i++) {
              const l = m.lines.slice(0, i + 1);
              setLast((x) => ({ ...x, lines: l }));
              await wait(reduce ? 50 : 650);
            }
            setLast((x) => ({ ...x, done: true }));
          }
        }
        await wait(3200);
      }
    })();
    return () => { alive = false; };
  }, [chats]);

  useEffect(() => { const el = bodyRef.current; if (el) el.scrollTop = el.scrollHeight; }, [msgs, thinking]);

  return (
    <div className={`card w-full max-w-md shadow-composer overflow-hidden ${className}`}>
      <div className="flex items-center gap-2.5 px-4 h-14 border-b border-line">
        <Logo className="h-8 w-8" />
        <div className="leading-tight min-w-0">
          <div className="text-sm font-semibold">{title}</div>
          <div className={`text-[11px] truncate ${thinking ? "text-accent" : "text-mute"}`}>{thinking ? "sedang mengetik…" : draft ? "kamu sedang mengetik…" : subtitle}</div>
        </div>
        <span className="chip ml-auto h-6"><span className="h-1.5 w-1.5 rounded-full bg-accent animate-pulse" />online</span>
      </div>

      <div ref={bodyRef} className="h-[280px] sm:h-[320px] overflow-hidden px-4 py-4 space-y-3 flex flex-col text-[14px] sm:text-[14.5px] leading-[1.6] antialiased">
        <div className="mt-auto" />
        <AnimatePresence initial={false}>
          {msgs.map((m, i) => (
            <motion.div key={i} layout initial={{ opacity: 0, y: 10, scale: 0.98 }} animate={{ opacity: 1, y: 0, scale: 1 }} transition={{ duration: 0.25 }}
              className={m.from === "user" ? "ml-auto max-w-[82%]" : m.from === "ai" ? "max-w-[90%]" : "w-full"}>
              {m.from === "user" && <div className="rounded-2xl rounded-br-md bg-accent text-white px-3.5 py-2 shadow-sm break-words">{m.text}</div>}
              {m.from === "ai" && (
                <div className="flex items-end gap-2">
                  <Logo className="h-6 w-6 shrink-0" />
                  <div className={`rounded-2xl rounded-bl-md bg-panel text-ink/90 px-3.5 py-2 break-words ${m.done ? "" : "caret-thin"}`}><RichText text={m.text} /></div>
                </div>
              )}
              {m.from === "term" && (
                <div className="rounded-xl border border-line bg-[#0f1211] text-[#e6ebe8] font-mono text-[11.5px] sm:text-[12px] leading-relaxed p-3 overflow-x-auto">
                  {m.lines.map((l, j) => <div key={j} className={j === 0 ? "text-white/55" : j === 1 ? "text-emerald-400" : ""}>{l}</div>)}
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
        <div className={`flex items-center gap-2 rounded-xl border bg-bg px-3 h-11 transition-colors ${draft ? "border-accent/50" : "border-line"}`}>
          <span className={`flex-1 min-w-0 truncate text-sm ${draft ? "text-ink caret-thin" : "text-mute"}`}>{draft || placeholder}</span>
          <span className={`h-8 w-8 rounded-lg grid place-items-center transition-colors ${draft ? "bg-accent text-white" : "bg-panel text-mute"}`}><Send size={15} /></span>
        </div>
      </div>
    </div>
  );
}
