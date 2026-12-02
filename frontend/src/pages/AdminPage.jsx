import { useEffect, useState } from "react";
import { ChevronRight, ExternalLink, Eye, EyeOff, Github, Globe, Loader2, LogOut, Radio, RefreshCw, ShieldCheck, Wrench } from "lucide-react";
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
import { refreshMaintenance, useMaintenance } from "../hooks/useMaintenance";

const fmt = (d) => (d ? new Date(d).toLocaleString("id-ID", { dateStyle: "medium", timeStyle: "short" }) : "-");

export default function AdminPage() {
  const { toast } = useApp();
  const mt = useMaintenance();
  const [admin, setAdmin] = useState(null); // null = cek, false = belum login
  const [form, setForm] = useState({ username: "", password: "" });
  const [busy, setBusy] = useState(false);
  const [showPw, setShowPw] = useState(false);
  const [mtBusy, setMtBusy] = useState(false);
  const [data, setData] = useState(null);

  // Maintenance langsung dari panel admin (khusus admin: server memverifikasi header admin)
  const toggleMaintenance = async () => {
    const enabled = !mt.enabled;
    if (enabled && !window.confirm("Aktifkan maintenance? Semua pengguna lain langsung tidak bisa memakai DEPAI V2.")) return;
    setMtBusy(true);
    try {
      await api.put("/api/admin/maintenance", { enabled, message: mt.message || null }, { headers: adminHeaders(loadAdmin()) });
      await refreshMaintenance();
      toast(enabled ? "Maintenance AKTIF — hanya admin yang bisa mengakses DEPAI V2" : "Maintenance dimatikan — DEPAI V2 kembali normal", "success");
    } catch (e) {
      if (e.status === 401) { saveAdmin(null); setAdmin(false); }
      toast(e.message, "error");
    } finally { setMtBusy(false); }
  };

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
              <div className="relative">
                <input className="input pr-11" type={showPw ? "text" : "password"} autoComplete="current-password" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} required />
                <button type="button" className="absolute right-1 top-1/2 -translate-y-1/2 icon-btn h-8 w-8" onClick={() => setShowPw((v) => !v)}
                  aria-label={showPw ? "Sembunyikan password" : "Lihat password"} title={showPw ? "Sembunyikan password" : "Lihat password"} aria-pressed={showPw}>
                  {showPw ? <EyeOff size={17} /> : <Eye size={17} />}
                </button>
              </div></div>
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

        <div className={`card p-4 space-y-3 ${mt.enabled ? "border-amber-500/60" : ""}`}>
          <div className="flex items-center gap-3">
            <span className="h-9 w-9 shrink-0 rounded-lg bg-amber-500/15 text-amber-600 dark:text-amber-400 grid place-items-center"><Wrench size={18} /></span>
            <span className="min-w-0 flex-1">
              <span className="block text-sm font-medium">Mode maintenance</span>
              <span className="block text-xs text-mute">Khusus admin</span>
            </span>
            <button type="button" role="switch" aria-checked={mt.enabled} aria-label="Mode maintenance" disabled={mtBusy} onClick={toggleMaintenance}
              className={`relative h-7 w-12 shrink-0 rounded-full transition-colors disabled:opacity-50 ${mt.enabled ? "bg-amber-500" : "bg-line"}`}>
              <span className={`absolute top-0.5 left-0.5 h-6 w-6 rounded-full bg-white shadow grid place-items-center transition-transform ${mt.enabled ? "translate-x-5" : ""}`}>
                {mtBusy && <Loader2 size={12} className="animate-spin text-mute" />}
              </span>
            </button>
          </div>
          <div className="flex items-end justify-between gap-3">
            <p className="text-xs text-mute">{mt.enabled ? "AKTIF — pengguna lain melihat halaman maintenance, hanya admin yang bisa masuk." : "Nonaktif — DEPAI V2 online untuk semua pengguna."}</p>
            <Link to="/admin/maintenance" className="shrink-0 h-8 px-2.5 rounded-lg text-xs text-mute hover:text-ink hover:bg-panel inline-flex items-center gap-1">Atur pesan <ChevronRight size={14} /></Link>
          </div>
        </div>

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
