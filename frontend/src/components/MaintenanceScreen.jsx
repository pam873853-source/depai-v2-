import { useEffect, useState } from "react";
import { Loader2, RefreshCw, ShieldCheck, Wrench } from "lucide-react";
import { Logo } from "./Logo";
import { api } from "../services/api";
import { saveAdmin } from "../services/adminAuth";
import { refreshMaintenance } from "../hooks/useMaintenance";
import { LINKS } from "../services/links";

export function sinceText(iso, now = Date.now()) {
  if (!iso) return "";
  const s = Math.max(0, Math.floor((now - new Date(iso).getTime()) / 1000));
  if (s < 60) return `${s} detik`;
  const m = Math.floor(s / 60);
  if (m < 60) return `${m} menit`;
  const h = Math.floor(m / 60);
  return h < 24 ? `${h} jam ${m % 60} menit` : `${Math.floor(h / 24)} hari ${h % 24} jam`;
}

export function useNow(ms = 1000) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => { const t = setInterval(() => setNow(Date.now()), ms); return () => clearInterval(t); }, [ms]);
  return now;
}

/** Halaman penuh untuk pengguna saat DEPAI V2 sedang maintenance. */
export default function MaintenanceScreen({ m }) {
  const now = useNow();
  const [owner, setOwner] = useState(false);
  const [form, setForm] = useState({ username: "", password: "" });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [checking, setChecking] = useState(false);

  const login = async (e) => {
    e.preventDefault(); setBusy(true); setErr("");
    try {
      const cred = { username: form.username.trim(), password: form.password };
      await api.post("/api/admin/login", cred);
      saveAdmin(cred);
      await refreshMaintenance();
    } catch (e2) { setErr(e2.message); } finally { setBusy(false); }
  };

  return (
    <div className="min-h-full h-full overflow-y-auto bg-bg">
      <div className="min-h-full flex flex-col items-center justify-center px-5 py-10 text-center">
        <div className="relative mb-6">
          <Logo className="h-24 w-24" />
          <span className="absolute -bottom-1 -right-1 h-9 w-9 rounded-full bg-amber-500 text-white grid place-items-center ring-4 ring-bg"><Wrench size={17} /></span>
        </div>
        <span className="inline-flex items-center gap-2 rounded-full border border-amber-500/40 bg-amber-500/10 px-3 py-1 text-xs font-medium text-amber-600 dark:text-amber-400">
          <span className="h-2 w-2 rounded-full bg-amber-500 animate-pulse" /> Maintenance sedang berlangsung
        </span>
        <h1 className="mt-4 text-2xl sm:text-3xl font-semibold tracking-tight max-w-lg">DEPAI V2 sedang melakukan maintenance</h1>
        <p className="mt-3 text-mute max-w-md leading-relaxed">{m.message || "DEPAI V2 sedang dalam perbaikan."}</p>
        {m.started_at && <p className="mt-2 text-xs text-mute tabular-nums">Dimulai {new Date(m.started_at).toLocaleString("id-ID", { dateStyle: "medium", timeStyle: "short" })} · berjalan {sinceText(m.started_at, now)}</p>}
        <p className="mt-1 text-xs text-mute">Halaman ini otomatis terbuka kembali begitu maintenance selesai.</p>

        <div className="mt-6 flex flex-wrap gap-2 justify-center">
          <button className="btn-outline" disabled={checking} onClick={async () => { setChecking(true); await refreshMaintenance(); setChecking(false); }}>
            {checking ? <Loader2 size={15} className="animate-spin" /> : <RefreshCw size={15} />} Cek lagi</button>
          <a className="btn-outline" href={LINKS.whatsapp} target="_blank" rel="noopener noreferrer">Info di Saluran WhatsApp</a>
        </div>

        <div className="mt-10 w-full max-w-xs">
          {!owner ? (
            <button className="text-xs text-mute hover:text-ink inline-flex items-center gap-1" onClick={() => setOwner(true)}><ShieldCheck size={13} /> Owner / Admin</button>
          ) : (
            <form onSubmit={login} className="card p-4 space-y-2 text-left">
              <p className="text-sm font-medium flex items-center gap-1.5"><ShieldCheck size={15} className="text-accent" /> Masuk sebagai owner</p>
              <input className="input" placeholder="Username" autoComplete="username" value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })} required />
              <input className="input" type="password" placeholder="Password" autoComplete="current-password" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} required />
              {err && <p className="text-xs text-danger">{err}</p>}
              <button className="btn-primary w-full justify-center" disabled={busy}>{busy && <Loader2 size={14} className="animate-spin" />} Masuk</button>
            </form>
          )}
        </div>
      </div>
    </div>
  );
}
