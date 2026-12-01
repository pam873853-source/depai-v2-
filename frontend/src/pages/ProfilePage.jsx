import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { Loader2, LogOut, Trash2 } from "lucide-react";
import { api } from "../services/api";
import { useApp } from "../hooks/useApp";
import { ConfirmDialog } from "../components/Modal";

export default function ProfilePage() {
  const { user, setUser, toast } = useApp();
  const nav = useNavigate();
  const [name, setName] = useState(user?.display_name || "");
  const [pw, setPw] = useState({ current_password: "", new_password: "" });
  const [busy, setBusy] = useState("");
  const [del, setDel] = useState(false);

  return (
    <div className="h-full overflow-y-auto">
      <div className="max-w-xl mx-auto px-4 py-6 space-y-6">
        <div className="flex items-center gap-4">
          <span className="h-14 w-14 rounded-full bg-accent-soft text-accent grid place-items-center text-xl font-semibold">{(user?.display_name || user?.email || "?").slice(0, 1).toUpperCase()}</span>
          <div className="min-w-0"><h1 className="text-xl font-semibold truncate">{user?.display_name}</h1><p className="text-sm text-mute truncate">{user?.email}</p>
            <p className="text-xs text-mute">Bergabung {user?.created_at ? new Date(user.created_at).toLocaleDateString("id-ID", { dateStyle: "long" }) : ""}</p></div>
        </div>
        <form className="card p-5 space-y-3" onSubmit={async (e) => { e.preventDefault(); setBusy("name");
          try { const r = await api.patch("/api/auth/profile", { display_name: name }); setUser(r.user); toast("Profil diperbarui", "success"); } catch (e2) { toast(e2.message, "error"); } finally { setBusy(""); } }}>
          <h2 className="font-medium">Profil</h2>
          <div><label className="label">Nama tampilan</label><input className="input" value={name} onChange={(e) => setName(e.target.value)} maxLength={120} /></div>
          <button className="btn-primary" disabled={busy === "name"}>{busy === "name" && <Loader2 size={14} className="animate-spin" />} Simpan</button>
        </form>
        <form className="card p-5 space-y-3" onSubmit={async (e) => { e.preventDefault(); setBusy("pw");
          try { await api.post("/api/auth/password", pw); setPw({ current_password: "", new_password: "" }); toast("Password diganti. Sesi lain telah dikeluarkan.", "success"); } catch (e2) { toast(e2.message, "error"); } finally { setBusy(""); } }}>
          <h2 className="font-medium">Ganti password</h2>
          <div><label className="label">Password saat ini</label><input className="input" type="password" required autoComplete="current-password" value={pw.current_password} onChange={(e) => setPw({ ...pw, current_password: e.target.value })} /></div>
          <div><label className="label">Password baru</label><input className="input" type="password" required minLength={8} autoComplete="new-password" value={pw.new_password} onChange={(e) => setPw({ ...pw, new_password: e.target.value })} /></div>
          <button className="btn-primary" disabled={busy === "pw"}>{busy === "pw" && <Loader2 size={14} className="animate-spin" />} Ganti password</button>
        </form>
        <div className="card p-5 flex flex-wrap gap-2">
          <button className="btn-outline" onClick={async () => { await api.post("/api/auth/logout"); setUser(null); nav("/login"); }}><LogOut size={15} /> Logout</button>
          <button className="btn-ghost text-danger" onClick={() => setDel(true)}><Trash2 size={15} /> Hapus akun</button>
        </div>
        <p className="text-[11px] text-center text-mute tracking-wide">DEPAI AI — ONE PLATFORM. MULTIPLE MODELS. LIMITLESS CREATIVITY.</p>
      </div>
      <ConfirmDialog open={del} danger title="Hapus akun?" confirmLabel="Hapus akun permanen" message="Akun, semua chat, file, project, API key, dan log pemakaian akan dihapus permanen."
        onClose={() => setDel(false)} onConfirm={async () => { await api.del("/api/auth/account"); setUser(null); nav("/login"); }} />
    </div>
  );
}
