import { useEffect, useState } from "react";
import { CheckCircle2, CircleAlert, CircleDashed, KeyRound, Loader2, PlugZap, RefreshCw, Trash2, Volume2 } from "lucide-react";
import { GithubConnectPanel } from "../components/GithubConnect";
import { AI_VOICES, getVoices, isLikelyFemale, loadVoiceSettings, rankVoices, saveVoiceSettings, speak, ttsSupported } from "../services/tts";
import { api } from "../services/api";
import { useApp } from "../hooks/useApp";
import { ConfirmDialog } from "../components/Modal";
import ModelSelector from "../components/ModelSelector";
import { DEFAULT_REPO_URL, loadAgentSettings, saveAgentSettings } from "../services/agentSettings";

const PROVIDERS = [
  { k: "openrouter", name: "OpenRouter API Key", desc: "Satu key untuk semua model (Claude, GPT, Gemini, DeepSeek, Qwen, Llama, Mistral, dll). Biaya & limit mengikuti akun OpenRouter kamu.", link: "https://openrouter.ai/keys", ph: "sk-or-v1-…" },
  { k: "tavily", name: "Tavily API Key (opsional)", desc: "Provider pencarian web utama untuk Search Mode.", link: "https://app.tavily.com", ph: "tvly-…" },
  { k: "brave", name: "Brave Search API Key (opsional)", desc: "Provider pencarian alternatif.", link: "https://brave.com/search/api/", ph: "BSA…" },
];

function StatusBadge({ cfg, server }) {
  if (!cfg) return server ? <span className="chip h-6 text-accent border-accent/40"><CheckCircle2 size={12} /> key server aktif</span>
    : <span className="chip h-6"><CircleDashed size={12} /> belum diatur</span>;
  if (cfg.status === "valid") return <span className="chip h-6 text-accent border-accent/40"><CheckCircle2 size={12} /> terhubung</span>;
  if (cfg.status === "invalid") return <span className="chip h-6 text-danger border-danger/40"><CircleAlert size={12} /> tidak valid</span>;
  return <span className="chip h-6 text-warn border-warn/40"><CircleAlert size={12} /> {cfg.status}</span>;
}

function KeyCard({ p, cfg, server, onChange }) {
  const { toast, loadModels } = useApp();
  const [val, setVal] = useState("");
  const [busy, setBusy] = useState("");
  const [del, setDel] = useState(false);
  const act = async (kind, fn) => { setBusy(kind); try { await fn(); } catch (e) { toast(e.message, "error"); } finally { setBusy(""); } };
  return (
    <div className="card p-5">
      <div className="flex flex-wrap items-center gap-2"><KeyRound size={16} className="text-accent" /><h3 className="font-medium">{p.name}</h3><span className="ml-auto"><StatusBadge cfg={cfg} server={server} /></span></div>
      <p className="text-sm text-mute mt-1">{p.desc} <a href={p.link} target="_blank" rel="noopener noreferrer" className="text-accent">Dapatkan key</a></p>
      {cfg && (
        <div className="text-xs text-mute mt-3 space-y-0.5">
          <p>Key tersimpan (terenkripsi): <span className="font-mono text-ink">{cfg.key_hint}</span></p>
          {cfg.status_message && <p>Status: {cfg.status_message}</p>}
          {cfg.last_validated_at && <p>Diuji: {new Date(cfg.last_validated_at).toLocaleString("id-ID")}</p>}
          {p.k === "openrouter" && cfg.metadata && (cfg.metadata.limit != null || cfg.metadata.usage != null) && (
            <p>Usage: ${Number(cfg.metadata.usage || 0).toFixed(4)}{cfg.metadata.limit != null ? ` · limit $${cfg.metadata.limit}` : ""}{cfg.metadata.is_free_tier ? " · free tier" : ""}</p>)}
        </div>
      )}
      <form className="flex flex-wrap gap-2 mt-3" onSubmit={(e) => { e.preventDefault(); if (!val.trim()) return; act("save", async () => {
        await api.put(`/api/settings/api-keys/${p.k}`, { api_key: val.trim() }); setVal(""); toast("API key tersimpan & tervalidasi", "success"); onChange(); if (p.k === "openrouter") loadModels(true); }); }}>
        <input type="password" autoComplete="off" className="input flex-1 min-w-[200px] font-mono text-sm" placeholder={cfg ? "Masukkan key baru untuk update" : p.ph} value={val} onChange={(e) => setVal(e.target.value)} aria-label={p.name} />
        <button className="btn-primary" disabled={!val.trim() || busy === "save"}>{busy === "save" && <Loader2 size={14} className="animate-spin" />}{cfg ? "Update API Key" : "Save API Key"}</button>
      </form>
      <div className="flex flex-wrap gap-2 mt-2">
        {p.k === "openrouter" && (cfg || server) && <button className="btn-outline h-9 text-sm" disabled={busy === "test"} onClick={() => act("test", async () => {
          const r = await api.post("/api/settings/api-keys/openrouter/test"); toast(r.message, r.ok ? "success" : "error"); onChange(); })}>
          {busy === "test" ? <Loader2 size={14} className="animate-spin" /> : <PlugZap size={14} />} Test Connection</button>}
        {p.k === "openrouter" && <button className="btn-outline h-9 text-sm" disabled={busy === "refresh"} onClick={() => act("refresh", async () => { const d = await loadModels(true); if (d) toast(`${d.count} model dimuat`); })}>
          {busy === "refresh" ? <Loader2 size={14} className="animate-spin" /> : <RefreshCw size={14} />} Refresh Models</button>}
        {cfg && <button className="btn-ghost h-9 text-sm text-danger" onClick={() => setDel(true)}><Trash2 size={14} /> Remove API Key</button>}
      </div>
      <ConfirmDialog open={del} danger title="Hapus API key?" confirmLabel="Hapus" message="Key akan dihapus permanen dari database. Fitur yang membutuhkannya tidak akan berfungsi sampai kamu menambahkan key lagi."
        onClose={() => setDel(false)} onConfirm={async () => { await api.del(`/api/settings/api-keys/${p.k}`); toast("API key dihapus"); onChange(); }} />
    </div>
  );
}

function VoiceSettings() {
  const { toast } = useApp();
  const [cfg, setCfg] = useState(loadVoiceSettings);
  const [voices, setVoices] = useState([]);
  useEffect(() => { getVoices().then((v) => setVoices(rankVoices(v, "id"))); }, []);
  const set = (patch) => setCfg(saveVoiceSettings(patch));
  if (!ttsSupported()) return null;
  const female = voices.filter(isLikelyFemale);
  const others = voices.filter((v) => !isLikelyFemale(v));
  return (
    <section className="card p-5 space-y-4">
      <div>
        <h2 className="text-sm font-semibold uppercase tracking-wider text-mute">Suara pembacaan</h2>
        <p className="text-sm text-mute mt-1">DEPAI bisa membacakan jawaban dengan suara perempuan (tombol speaker di bawah jawaban). Hanya di Chat Mode — Computer Mode tidak memakai suara.</p>
      </div>
      <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={!!cfg.autoRead} onChange={(e) => set({ autoRead: e.target.checked })} /> Bacakan jawaban otomatis</label>
      <div>
        <span className="label">Jenis suara</span>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
          {[["ai", "Suara AI natural", "Suara cewek muda yang smooth & ekspresif seperti Dola AI (Seed-TTS). Memakai kredit OpenRouter (sangat kecil)."],
            ["browser", "Suara perangkat", "Gratis & offline, tapi terdengar lebih kaku."]].map(([v, t, d]) => (
            <button key={v} type="button" onClick={() => set({ engine: v })}
              className={`text-left rounded-xl border p-3 transition ${cfg.engine === v ? "border-accent bg-accent-soft" : "border-line hover:bg-elev"}`}>
              <span className="block text-sm font-medium">{t}{v === "ai" && " (disarankan)"}</span>
              <span className="block text-xs text-mute mt-0.5">{d}</span>
            </button>))}
        </div>
      </div>
      {cfg.engine !== "browser" ? (
        <div>
          <label className="label" htmlFor="ai-voice">Suara cewek</label>
          <select id="ai-voice" className="input" value={cfg.aiVoice} onChange={(e) => set({ aiVoice: e.target.value })}>
            <optgroup label="Gaya Dola AI — Seed-TTS (paling natural)">
              {AI_VOICES.filter((v) => v.group === "dola").map((v) => <option key={v.id} value={v.id}>{v.label}</option>)}
            </optgroup>
            <optgroup label="Gemini (suara lama)">
              {AI_VOICES.filter((v) => v.group === "gemini").map((v) => <option key={v.id} value={v.id}>{v.label}</option>)}
            </optgroup>
          </select>
          <p className="text-xs text-mute mt-1">Bila suara AI gagal (mis. API key OpenRouter belum diisi / kredit habis), DEPAI otomatis memakai suara perangkat.</p>
        </div>
      ) : (
      <div>
        <label className="label" htmlFor="voice">Suara perangkat</label>
        <select id="voice" className="input" value={cfg.voiceURI} onChange={(e) => set({ voiceURI: e.target.value })}>
          <option value="">Otomatis (suara perempuan terbaik)</option>
          {female.length > 0 && <optgroup label="Suara perempuan">{female.map((v) => <option key={v.voiceURI} value={v.voiceURI}>{v.name} ({v.lang})</option>)}</optgroup>}
          {others.length > 0 && <optgroup label="Suara lain">{others.map((v) => <option key={v.voiceURI} value={v.voiceURI}>{v.name} ({v.lang})</option>)}</optgroup>}
        </select>
        <p className="text-xs text-mute mt-1">Daftar suara berasal dari perangkat/browser kamu. Bila tidak ada suara perempuan, nada suara dinaikkan otomatis.</p>
      </div>
      )}
      <div>
        <label className="label" htmlFor="rate">Kecepatan: {Number(cfg.rate).toFixed(1)}×</label>
        <input id="rate" type="range" min="0.6" max="1.6" step="0.1" value={cfg.rate} onChange={(e) => set({ rate: Number(e.target.value) })} className="w-full accent-accent" />
      </div>
      <button type="button" className="btn-outline" onClick={() => speak("Hai! Aku DEPAI, asisten AI kamu. Gimana, suaraku sekarang udah lebih enak didengar, kan? Yuk, tanya apa aja ke aku.", "test").catch((e) => toast(e.message, "error"))}>
        <Volume2 size={15} /> Tes suara</button>
    </section>
  );
}

function ComputerModeSettings() {
  const { toast } = useApp();
  const [cfg, setCfg] = useState(loadAgentSettings);
  const [token, setToken] = useState("");
  const [repo, setRepo] = useState(cfg.repo_url);
  const [ws, setWs] = useState(cfg.workspace_path);
  const [status, setStatus] = useState(null);
  useEffect(() => { api.get("/api/agent/status").then(setStatus).catch(() => {}); }, []);
  const save = (e) => {
    e.preventDefault();
    const r = repo.trim();
    if (r && !r.startsWith("https://github.com/")) { toast("Repo URL harus diawali https://github.com/", "error"); return; }
    const patch = { repo_url: r, workspace_path: ws.trim() };
    if (token.trim()) patch.github_token = token.trim();
    setCfg(saveAgentSettings(patch)); setToken(""); toast("Pengaturan Computer Mode disimpan", "success");
  };
  return (
    <section className="card p-5 space-y-4">
      <div>
        <h2 className="text-sm font-semibold uppercase tracking-wider text-mute">Computer Mode / Agent Mode</h2>
        <p className="text-sm text-mute mt-1">Agent bisa membuat & mengedit file, menjalankan terminal, lalu commit + push ke repo GitHub yang sama. Token disimpan di browser ini (localStorage) dan hanya dikirim ke server DEPAI saat agent berjalan. Kosongkan untuk memakai env <span className="font-mono">GITHUB_TOKEN</span> di server.</p>
      </div>
      <div className="rounded-xl border border-line p-4 space-y-2">
        <p className="text-sm font-medium">Akun GitHub</p>
        <p className="text-xs text-mute">Hubungkan akun GitHub agar DEPAI Computer bisa meng-update project kamu lewat link GitHub (disimpan terenkripsi di server).</p>
        <GithubConnectPanel />
      </div>
      <form className="space-y-4" onSubmit={save}>
        <div>
          <label className="label" htmlFor="gh-token">GitHub Token (khusus browser ini, opsional)</label>
          <input id="gh-token" type="password" autoComplete="off" className="input font-mono text-sm" value={token} onChange={(e) => setToken(e.target.value)}
            placeholder={cfg.github_token ? "Token tersimpan — isi untuk mengganti" : "ghp_… / github_pat_… (scope: repo / contents:write)"} />
          <p className="text-xs text-mute mt-1">
            {cfg.github_token ? "Token tersimpan di browser ini (tidak ditampilkan)." : status?.github_token_configured ? "Belum ada token di browser — server memakai env GITHUB_TOKEN." : "Belum ada token. Push ke GitHub butuh token."}
            {cfg.github_token && <button type="button" className="text-danger ml-2" onClick={() => { setCfg(saveAgentSettings({ github_token: "" })); toast("Token dihapus dari browser"); }}>Hapus token</button>}
          </p>
        </div>
        <div>
          <label className="label" htmlFor="gh-repo">Repo URL default</label>
          <input id="gh-repo" className="input font-mono text-sm" value={repo} onChange={(e) => setRepo(e.target.value)} placeholder={DEFAULT_REPO_URL} />
          <p className="text-xs text-mute mt-1">Dipakai bila prompt tidak berisi link GitHub. Link di prompt selalu diutamakan.</p>
        </div>
        <div>
          <label className="label" htmlFor="ws-path">Workspace path (opsional)</label>
          <input id="ws-path" className="input font-mono text-sm" value={ws} onChange={(e) => setWs(e.target.value)} placeholder={status?.workspace_root ? `${status.workspace_root}/nama-folder` : "/tmp/workspace/nama-folder"} />
          <p className="text-xs text-mute mt-1">Folder kerja di server bila tidak memakai repo GitHub. Harus di dalam {status?.workspace_root || "/tmp/workspace"}.</p>
        </div>
        <button className="btn-primary">Simpan Computer Mode</button>
      </form>
      {status && <p className="text-xs text-mute">Server: git {status.git_mode === "git" ? "CLI" : "via GitHub API"} · maks {status.max_steps} langkah · timeout terminal {status.shell_timeout} detik · status agent: <b>{status.status}</b></p>}
    </section>
  );
}

export default function SettingsPage() {
  const { toast, setTheme, refreshConversations } = useApp();
  const [d, setD] = useState(null);
  const [usage, setUsage] = useState(null);
  const [s, setS] = useState(null);
  const [saving, setSaving] = useState(false);
  const [delAll, setDelAll] = useState(false);

  const load = () => api.get("/api/settings").then((r) => { setD(r); setS(r.settings); }).catch((e) => toast(e.message, "error"));
  useEffect(() => { load(); api.get("/api/settings/usage").then(setUsage).catch(() => {}); }, []);
  if (!d || !s) return <div className="h-full grid place-items-center text-mute"><Loader2 className="animate-spin" /></div>;

  const set = (k, v) => setS((x) => ({ ...x, [k]: v }));
  const save = async () => {
    setSaving(true);
    try {
      const body = { theme: s.theme, language: s.language, default_model: s.default_model, streaming_enabled: s.streaming_enabled, temperature: s.temperature == null || s.temperature === "" ? null : Number(s.temperature),
        max_output_tokens: Number(s.max_output_tokens) || null, max_context_tokens: Number(s.max_context_tokens) || null, auto_summarize: s.auto_summarize,
        search_results_count: Number(s.search_results_count) || null, agent_max_steps: Number(s.agent_max_steps) || null };
      const r = await api.patch("/api/settings", body); setD(r); setS(r.settings); setTheme(r.settings.theme); toast("Pengaturan disimpan", "success");
    } catch (e) { toast(e.message, "error"); } finally { setSaving(false); }
  };
  const t = usage?.totals;

  return (
    <div className="h-full overflow-y-auto">
      <div className="max-w-3xl mx-auto px-4 py-6 space-y-8">
        <div><h1 className="text-2xl font-semibold tracking-tight">Settings</h1>
          <p className="text-sm text-mute mt-1">API key dienkripsi di server dan tidak pernah dikirim balik ke browser — hanya petunjuk 4 karakter terakhir yang ditampilkan.</p></div>

        <section className="space-y-3">
          <h2 className="text-sm font-semibold uppercase tracking-wider text-mute">API Configuration</h2>
          {PROVIDERS.map((p) => <KeyCard key={p.k} p={p} cfg={d.api_keys?.[p.k]} server={d.server?.[p.k === "openrouter" ? "openrouter_server_key" : p.k]} onChange={load} />)}
          <p className="text-xs text-mute">Sandbox terminal: <b>{d.server.sandbox_backend}</b> · batas upload {d.server.max_upload_mb} MB{d.server.searxng ? " · SearXNG aktif" : ""}. Tanpa key Tavily/Brave/SearXNG, Search Mode memakai web plugin OpenRouter (berbayar per pencarian di akun OpenRouter).</p>
        </section>

        <section className="card p-5 space-y-4">
          <h2 className="text-sm font-semibold uppercase tracking-wider text-mute">Model Preferences & Streaming</h2>
          <div><label className="label">Default Model</label><ModelSelector value={s.default_model} onChange={(v) => set("default_model", v)} /></div>
          <div className="grid sm:grid-cols-2 gap-4">
            <div><label className="label">Tema</label><select className="input" value={s.theme} onChange={(e) => set("theme", e.target.value)}><option value="system">Ikuti sistem</option><option value="light">Light</option><option value="dark">Dark</option></select></div>
            <div><label className="label">Bahasa sambutan</label><select className="input" value={s.language} onChange={(e) => set("language", e.target.value)}><option value="id">Bahasa Indonesia</option><option value="en">English</option></select></div>
            <div><label className="label">Temperature (kosong = default profil)</label><input className="input" type="number" step="0.1" min="0" max="2" value={s.temperature ?? ""} onChange={(e) => set("temperature", e.target.value)} /></div>
            <div><label className="label">Max output tokens</label><input className="input" type="number" min="64" value={s.max_output_tokens ?? ""} onChange={(e) => set("max_output_tokens", e.target.value)} /></div>
            <div><label className="label">Budget konteks (token)</label><input className="input" type="number" min="1000" value={s.max_context_tokens ?? ""} onChange={(e) => set("max_context_tokens", e.target.value)} /></div>
            <div><label className="label">Jumlah hasil pencarian</label><input className="input" type="number" min="1" max="10" value={s.search_results_count ?? ""} onChange={(e) => set("search_results_count", e.target.value)} /></div>
            <div><label className="label">Maks langkah agent (Computer Mode)</label><input className="input" type="number" min="1" max="50" value={s.agent_max_steps ?? ""} onChange={(e) => set("agent_max_steps", e.target.value)} /></div>
          </div>
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={!!s.streaming_enabled} onChange={(e) => set("streaming_enabled", e.target.checked)} /> Streaming respons</label>
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={!!s.auto_summarize} onChange={(e) => set("auto_summarize", e.target.checked)} /> Ringkas otomatis percakapan panjang</label>
          <button className="btn-primary" disabled={saving} onClick={save}>{saving && <Loader2 size={14} className="animate-spin" />} Simpan pengaturan</button>
        </section>

        <VoiceSettings />
        <ComputerModeSettings />

        <section className="card p-5">
          <h2 className="text-sm font-semibold uppercase tracking-wider text-mute mb-3">Usage Information</h2>
          {!usage ? <p className="text-sm text-mute">Memuat…</p> : (
            <>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                {[["Request", t?.requests ?? 0], ["Prompt token", t?.prompt_tokens ?? 0], ["Output token", t?.completion_tokens ?? 0], ["Biaya tercatat", t?.cost_usd != null ? `$${Number(t.cost_usd).toFixed(4)}` : "-"]].map(([l, v]) => (
                  <div key={l} className="rounded-lg bg-panel p-3"><p className="text-xs text-mute">{l}</p><p className="text-lg font-semibold tabular-nums">{typeof v === "number" ? v.toLocaleString("id-ID") : v}</p></div>
                ))}
              </div>
              {usage.openrouter_credits ? <p className="text-xs text-mute mt-3">Kredit OpenRouter: total ${Number(usage.openrouter_credits.total_credits ?? 0).toFixed(2)} · terpakai ${Number(usage.openrouter_credits.total_usage ?? 0).toFixed(4)}</p>
                : <p className="text-xs text-mute mt-3">Info kredit OpenRouter tidak tersedia (butuh key yang valid).</p>}
              {usage.by_model?.length > 0 && (
                <div className="mt-4 text-sm divide-y divide-line">
                  {usage.by_model.map((m) => <div key={m.model_id} className="flex justify-between py-1.5"><span className="font-mono text-xs truncate">{m.model_id}</span><span className="text-xs text-mute tabular-nums">{m.requests} req · {Number(m.tokens || 0).toLocaleString("id-ID")} tok</span></div>)}
                </div>
              )}
            </>
          )}
        </section>

        <section className="card p-5">
          <h2 className="text-sm font-semibold uppercase tracking-wider text-mute mb-2">Data</h2>
          <p className="text-sm text-mute">Hapus seluruh riwayat chat beserta pesannya. Project dan file tidak ikut terhapus.</p>
          <button className="btn-ghost text-danger mt-3" onClick={() => setDelAll(true)}><Trash2 size={15} /> Hapus semua riwayat chat</button>
        </section>
      </div>
      <ConfirmDialog open={delAll} danger title="Hapus semua riwayat?" confirmLabel="Hapus semua" message="Semua percakapan akan dihapus permanen dan tidak bisa dikembalikan."
        onClose={() => setDelAll(false)} onConfirm={async () => { const r = await api.del("/api/conversations"); toast(`${r.deleted} percakapan dihapus`); refreshConversations(); }} />
    </div>
  );
}
