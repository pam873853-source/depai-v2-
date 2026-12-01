import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Loader2, Power, ShieldCheck, Wrench } from "lucide-react";
import { api } from "../services/api";
import { adminHeaders, loadAdmin, saveAdmin } from "../services/adminAuth";
import { refreshMaintenance, useMaintenance } from "../hooks/useMaintenance";
import { sinceText, useNow } from "../components/MaintenanceScreen";
import { useApp } from "../hooks/useApp";

const DEFAULT_MSG = "DEPAI V2 sedang dalam perbaikan. Kami akan segera kembali — terima kasih atas kesabarannya.";

/** Panel owner: nyalakan / matikan mode maintenance DEPAI V2 (tersimpan di database, berlaku langsung). */
export default function MaintenancePage() {
  const { toast } = useApp();
  const m = useMaintenance();
  const now = useNow();
  const [cred] = useState(loadAdmin);
  const [state, setState] = useState(null);
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!cred) return;
    api.get("/api/admin/maintenance", { headers: adminHeaders(cred) })
      .then((s) => { setState(s); setMsg(s.message === DEFAULT_MSG ? "" : s.message); })
      .catch((e) => { if (e.status === 401) saveAdmin(null); toast(e.message, "error"); });
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  // ikuti perubahan dari server (mis. diubah dari perangkat lain)
  useEffect(() => { if (state && m.loaded && m.enabled !== state.enabled) setState((s) => ({ ...s, enabled: m.enabled, started_at: m.started_at, message: m.message })); }, [m.enabled]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!cred) {
    return (
      <div className="h-full grid place-items-center px-4">
        <div className="card p-6 max-w-sm text-center space-y-3">
          <ShieldCheck className="mx-auto text-accent" />
          <p className="font-medium">Khusus owner / admin</p>
          <p className="text-sm text-mute">Masuk ke panel admin dulu untuk mengatur maintenance.</p>
          <Link to="/admin" className="btn-primary justify-center">Login admin</Link>
        </div>
      </div>
    );
  }

  const toggle = async (enabled) => {
    if (enabled && !window.confirm("Aktifkan maintenance? Semua pengguna lain langsung tidak bisa memakai DEPAI V2.")) return;
    setBusy(true);
    try {
      const s = await api.put("/api/admin/maintenance", { enabled, message: msg.trim() || null }, { headers: adminHeaders(cred) });
      setState(s); await refreshMaintenance();
      toast(enabled ? "Maintenance AKTIF — hanya kamu yang bisa mengakses DEPAI V2" : "Maintenance dimatikan — DEPAI V2 kembali normal", "success");
    } catch (e) { toast(e.message, "error"); } finally { setBusy(false); }
  };

  const on = !!state?.enabled;
  return (
    <div className="h-full overflow-y-auto">
      <div className="max-w-2xl mx-auto px-4 py-6 space-y-5">
        <div className="flex items-center gap-3">
          <span className="h-11 w-11 rounded-xl bg-amber-500/15 text-amber-600 dark:text-amber-400 grid place-items-center shrink-0"><Wrench size={22} /></span>
          <div className="min-w-0">
            <h1 className="text-xl font-semibold">Maintenance</h1>
            <p className="text-sm text-mute">Saat aktif, hanya kamu (owner) yang bisa memakai DEPAI V2.</p>
          </div>
        </div>

        {!state ? <div className="card p-8 grid place-items-center"><Loader2 className="animate-spin text-mute" /></div> : (
          <>
            <div className={`card p-5 space-y-4 ${on ? "border-amber-500/60" : ""}`}>
              <div className="flex items-center gap-3 flex-wrap">
                <span className={`h-3 w-3 rounded-full ${on ? "bg-amber-500 animate-pulse" : "bg-emerald-500"}`} />
                <div className="min-w-0 flex-1">
                  <p className="font-semibold">{on ? "Maintenance AKTIF" : "DEPAI V2 normal (online)"}</p>
                  <p className="text-xs text-mute tabular-nums">
                    {on ? `Sejak ${new Date(state.started_at).toLocaleString("id-ID", { dateStyle: "medium", timeStyle: "short" })} · ${sinceText(state.started_at, now)}`
                      : state.updated_at ? `Terakhir diubah ${new Date(state.updated_at).toLocaleString("id-ID", { dateStyle: "medium", timeStyle: "short" })}` : "Belum pernah maintenance"}
                  </p>
                </div>
              </div>
              <div>
                <label className="label" htmlFor="mt-msg">Pesan untuk pengguna (opsional)</label>
                <textarea id="mt-msg" rows={4} maxLength={500} className="input resize-none" value={msg} onChange={(e) => setMsg(e.target.value)} placeholder={DEFAULT_MSG} />
                <p className="text-xs text-mute mt-1">Tampil di halaman maintenance dan sebagai balasan saat pengguna mengirim pesan.</p>
              </div>
              <button disabled={busy} onClick={() => toggle(!on)}
                className={`w-full justify-center inline-flex items-center gap-2 rounded-xl px-4 py-3 font-medium text-white transition disabled:opacity-60 ${on ? "bg-emerald-600 hover:bg-emerald-700" : "bg-amber-600 hover:bg-amber-700"}`}>
                {busy ? <Loader2 size={17} className="animate-spin" /> : <Power size={17} />}
                {on ? "Matikan maintenance" : "Aktifkan maintenance"}
              </button>
              {on && <button disabled={busy} className="btn-outline w-full justify-center" onClick={() => toggle(true)}>Simpan pesan</button>}
            </div>

            <div className="card p-5 text-sm space-y-2">
              <p className="font-medium">Cara kerja</p>
              <ul className="list-disc pl-5 space-y-1 text-mute">
                <li>Status disimpan di database server, jadi berlaku untuk semua pengguna di semua perangkat.</li>
                <li>Server langsung menolak semua akses pengguna lain (chat, Computer Mode, file, project) dengan pesan maintenance.</li>
                <li>Browser pengguna mengecek status setiap 5 detik: halaman maintenance muncul dan hilang otomatis tanpa reload.</li>
                <li>Kamu tetap bisa memakai DEPAI V2 di browser yang sudah login admin.</li>
              </ul>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
