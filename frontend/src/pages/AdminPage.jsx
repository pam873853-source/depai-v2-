import { useEffect, useState } from "react";
import { ChevronRight, ExternalLink, Github, Globe, Loader2, LogOut, Radio, RefreshCw, ShieldCheck, Wrench } from "lucide-react";
import { Link } from "react-router-dom";
import { api } from "../services/api";
import { useApp } from "../hooks/useApp";
import { LINKS } from "../services/links";

function LinkCard({ icon: Icon, title, href, color }) {
  return (
    <a href={href} target="_blank" rel="noopener noreferrer" className="card p-4 flex items-center gap-3 hover:border-accent transition-colors min-w-0">
      <span className="h-9 w-9 shrink-0 rounded-lg bg-accent-soft grid place-items-center"><Icon size={18} style={color ? { color } : undefined} className={color ? "" : "text-accent"} /></span>
      <span className="min-w-0 flex-1">
        <span className="block text-sm font-medium">{title}</span>
        <span className="block text-xs text-mute break-all">{href}</span>
      </span>
      <ExternalLink size={15} className="text-mute shrink-0" />
    </a>
  );
}

function Links({ links }) {
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      <LinkCard icon={Globe} title="Base URL DEPAI" href={links?.base_url || LINKS.baseUrl} />
      <LinkCard icon={Radio} title="Saluran WhatsApp" href={links?.whatsapp_channel || LINKS.whatsapp} color="#25D366" />
      <LinkCard icon={Github} title="GitHub Developer" href={links?.github || LINKS.github} />
    </div>
  );
}

// Username & password admin disimpan di localStorage (sesuai permintaan owner) dan dikirim lewat header.
import { adminHeaders, loadAdmin, saveAdmin } from "../services/adminAuth";
import { useMaintenance } from "../hooks/useMaintenance";

const fmt = (d) => (d ? new Date(d).toLocaleString("id-ID", { dateStyle: "medium", timeStyle: "short" }) : "-");

export default function AdminPage() {
  const { toast } = useApp();
  const mt = useMaintenance();
  const [admin, setAdmin] = useState(null); // null = cek, false = belum login
  const [form, setForm] = useState({ username: "", password: "" });
  const [busy, setBusy] = useState(false);
  const [data, setData] = useState(null);

  const load = () => api.get("/api/admin/overview", { headers: adminHeaders(loadAdmin()) }).then(setData)
    .catch((e) => { if (e.status === 401) { saveAdmin(null); setAdmin(false); } else toast(e.message, "error"); });
  useEffect(() => { setAdmin(!!loadAdmin()); }, []);
  useEffect(() => { if (admin) load(); }, [admin]);

  if (admin === null) return <div className="h-full grid place-items-center"><Loader2 className="animate-spin text-mute" /></div>;

  if (!admin) {
    return (
      <div className="h-full overflow-y-auto">
        <div className="max-w-md mx-auto px-4 py-8 space-y-5">
          <div className="text-center space-y-2">
            <span className="mx-auto h-12 w-12 rounded-2xl bg-accent-soft text-accent grid place-items-center"><ShieldCheck size={24} /></span>
            <h1 className="text-xl font-semibold">Owner / Admin</h1>
            <p className="text-sm text-mute">Masuk dengan akun owner untuk membuka panel admin DEPAI.</p>
          </div>
          <form className="card p-5 space-y-3" onSubmit={async (e) => {
            e.preventDefault(); setBusy(true);
            try { const cred = { username: form.username.trim(), password: form.password }; await api.post("/api/admin/login", cred); saveAdmin(cred); setForm({ username: "", password: "" }); setAdmin(true); toast("Login admin berhasil", "success"); }
            catch (e2) { toast(e2.message, "error"); } finally { setBusy(false); }
          }}>
            <div><label className="label">Username</label>
              <input className="input" autoComplete="username" value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })} required /></div>
            <div><label className="label">Password</label>
              <input className="input" type="password" autoComplete="current-password" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} required /></div>
            <button className="btn-primary w-full justify-center" disabled={busy}>{busy && <Loader2 size={14} className="animate-spin" />} Masuk sebagai admin</button>
          </form>
          <Links />
        </div>
      </div>
    );
  }

  const s = data?.stats || {};
  return (
    <div className="h-full overflow-y-auto">
      <div className="max-w-4xl mx-auto px-4 py-6 space-y-6">
        <div className="flex items-center gap-3 flex-wrap">
          <span className="h-11 w-11 rounded-xl bg-accent-soft text-accent grid place-items-center shrink-0"><ShieldCheck size={22} /></span>
          <div className="min-w-0 flex-1">
            <h1 className="text-xl font-semibold">Panel Admin</h1>
            <p className="text-sm text-mute truncate">Masuk sebagai <b className="text-ink">{data?.username || "OLPI STORE"}</b></p>
          </div>
          <div className="w-full sm:w-auto flex gap-2">
          <button className="btn-outline flex-1 sm:flex-none justify-center" onClick={load}><RefreshCw size={15} /> Muat ulang</button>
          <button className="btn-ghost flex-1 sm:flex-none justify-center" onClick={() => { saveAdmin(null); setData(null); setAdmin(false); }}><LogOut size={15} /> Keluar</button>
          </div>
        </div>

        <Link to="/admin/maintenance" className={`card p-4 flex items-center gap-3 hover:border-accent transition-colors ${mt.enabled ? "border-amber-500/60" : ""}`}>
          <span className="h-9 w-9 shrink-0 rounded-lg bg-amber-500/15 text-amber-600 dark:text-amber-400 grid place-items-center"><Wrench size={18} /></span>
          <span className="min-w-0 flex-1">
            <span className="block text-sm font-medium">Maintenance</span>
            <span className="block text-xs text-mute">{mt.enabled ? "AKTIF — hanya kamu yang bisa mengakses DEPAI V2" : "Nonaktif — DEPAI V2 online untuk semua pengguna"}</span>
          </span>
          <span className={`h-2.5 w-2.5 rounded-full ${mt.enabled ? "bg-amber-500 animate-pulse" : "bg-emerald-500"}`} />
          <ChevronRight size={16} className="text-mute" />
        </Link>

        <Links links={data?.links} />

        <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
          {[["Pengguna", s.users], ["Baru 24 jam", s.users_today], ["Percakapan", s.conversations], ["Pesan", s.messages], ["Projects", s.projects]].map(([k, v]) => (
            <div key={k} className="card p-4"><p className="text-xs text-mute">{k}</p><p className="text-2xl font-semibold tabular-nums">{data ? (v ?? 0) : "…"}</p></div>
          ))}
        </div>

        <div className="card p-5 space-y-3">
          <h2 className="font-medium">Pengguna terbaru</h2>
          {!data?.recent_users?.length ? <p className="text-sm text-mute">Belum ada data.</p> : (
            <div className="divide-y divide-line">
              {data.recent_users.map((u) => (
                <div key={u.email} className="py-2 flex items-center gap-3 text-sm min-w-0">
                  <span className="h-7 w-7 shrink-0 rounded-full bg-accent-soft text-accent grid place-items-center text-xs font-semibold">{(u.display_name || u.email || "?").slice(0, 1).toUpperCase()}</span>
                  <span className="min-w-0 flex-1"><span className="block truncate">{u.display_name || "-"}</span><span className="block text-xs text-mute truncate">{u.email}</span></span>
                  <span className="text-xs text-mute shrink-0 hidden sm:block">{fmt(u.created_at)}</span>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="card p-5 space-y-3">
          <div className="flex items-center justify-between gap-2">
            <h2 className="font-medium">Computer Mode</h2>
            <span className="chip">{data?.agent?.running || 0} berjalan · {data?.agent?.git_mode === "git" ? "git" : "GitHub API"}</span>
          </div>
          {!data?.agent?.recent?.length ? <p className="text-sm text-mute">Belum ada run agent di instance server ini.</p> : (
            <div className="divide-y divide-line">
              {data.agent.recent.map((r) => (
                <div key={r.run_id} className="py-2 text-sm min-w-0">
                  <div className="flex items-center gap-2"><span className="chip">{r.status}</span><span className="text-xs text-mute">{fmt(r.started_at * 1000)}</span></div>
                  <p className="truncate mt-1">{r.prompt}</p>
                </div>
              ))}
            </div>
          )}
          <p className="text-xs text-mute">Login GitHub (OAuth) di server: {data?.server?.github_oauth ? "aktif" : "belum dikonfigurasi (pengguna memakai Personal Access Token)"}.</p>
        </div>
      </div>
    </div>
  );
}
