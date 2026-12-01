import { useEffect, useState } from "react";
import { CheckCircle2, ExternalLink, Github, KeyRound, Loader2, Unplug } from "lucide-react";
import { api } from "../services/api";
import { useApp } from "../hooks/useApp";
import { Modal } from "./Modal";
import { LINKS } from "../services/links";

export const fetchGithubStatus = () => api.get("/api/github/status").catch(() => ({ connected: false }));

/** Panel hubungkan akun GitHub: OAuth (bila tersedia) atau Personal Access Token. Token tidak pernah ditampilkan lagi. */
export function GithubConnectPanel({ onConnected, compact }) {
  const { toast } = useApp();
  const [st, setSt] = useState(null);
  const [token, setToken] = useState("");
  const [busy, setBusy] = useState("");

  const refresh = () => fetchGithubStatus().then(setSt);
  useEffect(() => { refresh(); }, []);

  if (!st) return <div className="py-3 grid place-items-center"><Loader2 size={18} className="animate-spin text-mute" /></div>;

  if (st.connected) {
    return (
      <div className="flex items-center gap-3 min-w-0">
        {st.avatar_url ? <img src={st.avatar_url} alt="" className="h-9 w-9 rounded-full shrink-0" /> : <Github size={22} />}
        <div className="min-w-0 flex-1">
          <p className="text-sm font-medium flex items-center gap-1.5"><CheckCircle2 size={15} className="text-accent" /> Terhubung ke GitHub</p>
          <p className="text-xs text-mute truncate">@{st.login}{st.scopes ? ` · scope: ${st.scopes}` : ""}</p>
        </div>
        <button className="btn-ghost" disabled={busy === "del"} onClick={async () => {
          setBusy("del"); try { await api.del("/api/github/token"); toast("Akun GitHub diputus", "success"); await refresh(); } catch (e) { toast(e.message, "error"); } finally { setBusy(""); }
        }}><Unplug size={15} /> Putuskan</button>
      </div>
    );
  }

  return (
    <div className="space-y-3">
      {st.oauth_available && (
        <a href={api.url("/api/github/oauth/start")} className="btn-primary w-full justify-center"><Github size={16} /> Hubungkan dengan GitHub</a>
      )}
      <form className="space-y-2" onSubmit={async (e) => {
        e.preventDefault(); if (!token.trim()) return; setBusy("save");
        try { const r = await api.put("/api/github/token", { token: token.trim() }); setToken(""); toast(`Terhubung sebagai @${r.login}`, "success"); await refresh(); onConnected?.(r); }
        catch (e2) { toast(e2.message, "error"); } finally { setBusy(""); }
      }}>
        <label className="label">{st.oauth_available ? "Atau tempel Personal Access Token" : "Personal Access Token GitHub"}</label>
        <div className="flex gap-2">
          <input className="input flex-1 min-w-0" type="password" autoComplete="off" placeholder="ghp_… / github_pat_…" value={token} onChange={(e) => setToken(e.target.value)} />
          <button className="btn-primary shrink-0" disabled={busy === "save" || !token.trim()}>{busy === "save" ? <Loader2 size={14} className="animate-spin" /> : <KeyRound size={15} />} Hubungkan</button>
        </div>
        <a href={st.token_help_url || LINKS.githubTokenNew} target="_blank" rel="noopener noreferrer" className="text-xs text-accent inline-flex items-center gap-1 hover:underline">
          Buat token baru (scope <b>repo</b>) di GitHub <ExternalLink size={12} />
        </a>
        {!compact && <p className="text-xs text-mute">Token disimpan terenkripsi di server DEPAI, tidak pernah ditampilkan lagi, dan hanya dipakai Computer Mode untuk clone/commit/push ke repo kamu.</p>}
      </form>
    </div>
  );
}

/** Modal "DEPAI meminta akses ke akun GitHub kamu" — muncul saat Computer Mode diminta update project lewat link GitHub. */
export function GithubAccessModal({ open, repo, serverToken, onClose, onContinue }) {
  return (
    <Modal open={open} onClose={onClose} title="DEPAI meminta akses GitHub">
      <div className="space-y-4">
        <div className="flex items-start gap-3">
          <span className="h-10 w-10 shrink-0 rounded-xl bg-accent-soft text-accent grid place-items-center"><Github size={20} /></span>
          <p className="text-sm text-mute leading-relaxed">
            Untuk meng-update project{repo ? <> <b className="text-ink break-all">{repo}</b></> : ""}, DEPAI Computer perlu akses ke akun GitHub kamu
            (clone, commit, dan push). Izinkan akses dengan menghubungkan akun GitHub.
          </p>
        </div>
        <GithubConnectPanel compact onConnected={() => onContinue(true)} />
        <p className="text-xs text-mute">Developer DEPAI: <a href={LINKS.github} target="_blank" rel="noopener noreferrer" className="text-accent hover:underline">github.com/pam873853-source</a></p>
        <div className="flex justify-end gap-2 pt-1">
          <button className="btn-ghost" onClick={onClose}>Batal</button>
          <button className="btn-outline" onClick={() => onContinue(false)}>{serverToken ? "Lanjut pakai akses server" : "Lanjut tanpa akses (baca saja)"}</button>
        </div>
      </div>
    </Modal>
  );
}
