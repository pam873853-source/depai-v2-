import { useEffect, useMemo, useState } from "react";
import { BarChart3, Clock, Coins, ExternalLink, KeyRound, Loader2, MessageSquare, Pause, Play, RefreshCw, Trash2, Zap } from "lucide-react";
import { api } from "../services/api";
import { useApp } from "../hooks/useApp";

const fmt = (n) => Number(n || 0).toLocaleString("id-ID");
const usd = (n) => (n == null ? "—" : `$${Number(n).toFixed(Number(n) < 1 ? 4 : 2)}`);
const PURPOSE = {
  chat: "Chat", agent_step: "Chat + tools / Computer Mode", agent: "Computer Mode", playground: "AI Playground", code_studio: "AI Code Studio", github: "GitHub AI",
  depai_studio: "DEPAI Studio", title: "Judul otomatis", voice: "Panggilan suara", summary: "Ringkasan", image: "Gambar",
};

function Stat({ icon: Icon, label, value, sub }) {
  return (
    <div className="card p-4">
      <p className="text-xs text-mute flex items-center gap-1.5"><Icon size={13} /> {label}</p>
      <p className="text-xl font-semibold mt-1 tabular-nums">{value}</p>
      {sub && <p className="text-[11px] text-mute mt-0.5">{sub}</p>}
    </div>
  );
}

/** Grafik batang bertumpuk (prompt + completion) per hari, SVG murni. */
function DailyChart({ rows, days }) {
  const [hover, setHover] = useState(null);
  const data = useMemo(() => {
    const map = Object.fromEntries((rows || []).map((r) => [r.day.slice(0, 10), r]));
    const out = [];
    for (let i = days - 1; i >= 0; i--) {
      const d = new Date(); d.setHours(0, 0, 0, 0); d.setDate(d.getDate() - i);
      const k = new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
      const r = map[k] || Object.values(map).find((x) => new Date(x.day).toDateString() === d.toDateString());
      out.push({ k, d, p: Number(r?.prompt_tokens || 0), c: Number(r?.completion_tokens || 0), req: Number(r?.requests || 0), cost: r?.cost_usd });
    }
    return out;
  }, [rows, days]);
  const max = Math.max(1, ...data.map((x) => x.p + x.c));
  const W = 720, H = 200, pad = 28, bw = (W - pad) / data.length;
  return (
    <div className="relative">
      <svg viewBox={`0 0 ${W} ${H + 22}`} className="w-full h-auto" role="img" aria-label="Token per hari">
        {[0, 0.5, 1].map((t) => (
          <g key={t}>
            <line x1={pad} x2={W} y1={H - t * (H - 10)} y2={H - t * (H - 10)} className="stroke-line" strokeDasharray="3 3" />
            <text x={pad - 4} y={H - t * (H - 10) + 3} textAnchor="end" className="fill-mute" fontSize="9">{t ? (max * t >= 10000 ? fmt(Math.round(max * t / 1000)) + "k" : fmt(Math.round(max * t))) : "0"}</text>
          </g>
        ))}
        {data.map((x, i) => {
          const hp = (x.p / max) * (H - 10), hc = (x.c / max) * (H - 10), xx = pad + i * bw + bw * 0.15, w = bw * 0.7;
          return (
            <g key={x.k} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)} onClick={() => setHover(i)}>
              <rect x={pad + i * bw} y={0} width={bw} height={H} fill="transparent" />
              <rect x={xx} y={H - hp} width={w} height={hp} rx="1.5" className="fill-accent/40" />
              <rect x={xx} y={H - hp - hc} width={w} height={hc} rx="1.5" className="fill-accent" />
              {(data.length <= 14 || i % Math.ceil(data.length / 10) === 0) && (
                <text x={xx + w / 2} y={H + 14} textAnchor="middle" className="fill-mute" fontSize="9">{x.d.getDate()}/{x.d.getMonth() + 1}</text>
              )}
            </g>
          );
        })}
      </svg>
      {hover != null && (
        <div className="absolute top-0 right-0 card px-3 py-2 text-xs shadow pointer-events-none">
          <p className="font-medium">{data[hover].d.toLocaleDateString("id-ID", { weekday: "short", day: "numeric", month: "short" })}</p>
          <p className="text-mute">{fmt(data[hover].req)} permintaan</p>
          <p>Prompt: {fmt(data[hover].p)} · Output: {fmt(data[hover].c)}</p>
          <p className="text-mute">Biaya: {usd(data[hover].cost)}</p>
        </div>
      )}
      <div className="flex gap-4 text-[11px] text-mute mt-1">
        <span className="flex items-center gap-1"><span className="h-2 w-2 rounded-sm bg-accent/40" /> Token prompt</span>
        <span className="flex items-center gap-1"><span className="h-2 w-2 rounded-sm bg-accent" /> Token output</span>
      </div>
    </div>
  );
}

function Bars({ rows, label, total }) {
  if (!rows?.length) return <p className="text-sm text-mute">Belum ada data.</p>;
  const max = Math.max(1, ...rows.map((r) => Number(r.tokens || 0)));
  return (
    <div className="space-y-2">
      {rows.map((r) => (
        <div key={label(r)}>
          <div className="flex justify-between gap-2 text-xs">
            <span className="truncate font-mono">{label(r)}</span>
            <span className="text-mute tabular-nums shrink-0">{fmt(r.requests)} req · {fmt(r.tokens)} tok · {usd(r.cost_usd)}</span>
          </div>
          <div className="h-1.5 rounded-full bg-panel mt-1 overflow-hidden">
            <div className="h-full bg-accent rounded-full" style={{ width: `${(Number(r.tokens || 0) / max) * 100}%` }} />
          </div>
          {total > 0 && <p className="text-[10px] text-mute text-right">{((Number(r.tokens || 0) / total) * 100).toFixed(1)}%</p>}
        </div>
      ))}
    </div>
  );
}


const usd6 = (n) => (n == null ? "—" : `$${Number(n).toFixed(Number(n) !== 0 && Math.abs(Number(n)) < 0.01 ? 6 : 4)}`);

function CostBars({ rows }) {
  const [hover, setHover] = useState(null);
  if (!rows?.length) return <p className="text-sm text-mute">Belum ada aktivitas 30 hari terakhir.</p>;
  const max = Math.max(1e-9, ...rows.map((r) => r.usage));
  const W = 720, H = 160, bw = W / rows.length;
  return (
    <div className="relative">
      <svg viewBox={`0 0 ${W} ${H + 18}`} className="w-full h-auto" role="img" aria-label="Biaya per hari (OpenRouter Activity)">
        {rows.map((r, i) => {
          const h = Math.max(1, (r.usage / max) * (H - 8));
          return (
            <g key={r.date} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)} onClick={() => setHover(i)}>
              <rect x={i * bw} y={0} width={bw} height={H} fill="transparent" />
              <rect x={i * bw + bw * 0.15} y={H - h} width={bw * 0.7} height={h} rx="1.5" className="fill-accent" />
              {(rows.length <= 12 || i % Math.ceil(rows.length / 10) === 0) && <text x={i * bw + bw / 2} y={H + 13} textAnchor="middle" className="fill-mute" fontSize="9">{r.date.slice(5)}</text>}
            </g>
          );
        })}
      </svg>
      {hover != null && (
        <div className="absolute top-0 right-0 card px-3 py-2 text-xs shadow pointer-events-none">
          <p className="font-medium">{rows[hover].date} (UTC)</p>
          <p>Biaya: {usd6(rows[hover].usage)}</p>
          <p className="text-mute">{fmt(rows[hover].requests)} permintaan · {fmt(rows[hover].prompt_tokens + rows[hover].completion_tokens)} token</p>
        </div>
      )}
    </div>
  );
}

function ProvisioningForm({ has, onSaved }) {
  const { toast } = useApp();
  const [k, setK] = useState("");
  const [busy, setBusy] = useState(false);
  if (has) return (
    <button className="btn-ghost h-8 text-xs" onClick={async () => { await api.del("/api/settings/api-keys/openrouter_provisioning"); toast("Provisioning key dihapus", "success"); onSaved(); }}>
      <Trash2 size={13} /> Hapus provisioning key
    </button>
  );
  return (
    <form className="flex flex-wrap gap-2" onSubmit={async (e) => {
      e.preventDefault(); if (!k.trim()) return; setBusy(true);
      try { await api.put("/api/settings/api-keys/openrouter_provisioning", { api_key: k.trim() }); setK(""); toast("Provisioning key tersimpan", "success"); onSaved(); }
      catch (err) { toast(err.message, "error"); } finally { setBusy(false); }
    }}>
      <input className="input h-9 flex-1 min-w-[200px]" type="password" autoComplete="off" placeholder="Provisioning key OpenRouter (sk-or-v1-…)" value={k} onChange={(e) => setK(e.target.value)} />
      <button className="btn-primary h-9" disabled={busy || !k.trim()}>{busy ? <Loader2 size={14} className="animate-spin" /> : <KeyRound size={14} />} Simpan</button>
      <a className="text-xs text-accent inline-flex items-center gap-1 w-full" href="https://openrouter.ai/settings/provisioning-keys" target="_blank" rel="noopener noreferrer">Buat provisioning key di OpenRouter <ExternalLink size={11} /></a>
    </form>
  );
}

function OpenRouterLive() {
  const { toast } = useApp();
  const [d, setD] = useState(null);
  const [paused, setPaused] = useState(false);
  const [loading, setLoading] = useState(false);
  const [tick, setTick] = useState(0);
  const load = () => {
    setLoading(true);
    api.get("/api/settings/usage/live").then(setD).catch((e) => toast(e.message, "error")).finally(() => setLoading(false));
  };
  useEffect(load, [tick]);
  useEffect(() => {
    if (paused) return;
    const t = setInterval(() => { if (!document.hidden) setTick((x) => x + 1); }, 10000);
    return () => clearInterval(t);
  }, [paused]);

  if (!d) return <div className="card p-6 grid place-items-center"><Loader2 className="animate-spin text-mute" /></div>;
  if (!d.connected) return <div className="card p-4 text-sm text-mute">{d.message}</div>;
  const k = d.key, c = d.credits, a = d.activity, fm = k?.free_model_daily_requests;
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-sm font-medium flex items-center gap-2">
          <span className={`h-2 w-2 rounded-full ${paused ? "bg-mute" : "bg-emerald-500 animate-pulse"}`} /> Live dari OpenRouter
          <span className="text-xs text-mute font-normal">diperbarui {new Date(d.fetched_at).toLocaleTimeString("id-ID")}{paused ? " · dijeda" : " · tiap 10 detik"}</span>
        </h2>
        <div className="flex gap-1">
          <button className="icon-btn h-8 w-8" onClick={() => setPaused((p) => !p)} aria-label={paused ? "Lanjutkan" : "Jeda"}>{paused ? <Play size={14} /> : <Pause size={14} />}</button>
          <button className="icon-btn h-8 w-8" onClick={() => setTick((x) => x + 1)} aria-label="Muat ulang">{loading ? <Loader2 size={14} className="animate-spin" /> : <RefreshCw size={14} />}</button>
        </div>
      </div>
      {d.shared_server_key && <p className="text-xs text-mute card p-3">Kamu memakai API key bersama server, jadi saldo dan aktivitas akun OpenRouter tidak ditampilkan. Simpan API key OpenRouter milikmu di Settings.</p>}
      {(k || c) && (
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
          <Stat icon={Coins} label="Saldo kredit" value={c ? usd(c.remaining) : "—"} sub={c ? `dibeli ${usd(c.total_credits)} · terpakai ${usd6(c.total_usage)}` : ""} />
          <Stat icon={Zap} label="Hari ini (UTC)" value={usd6(k?.usage_daily)} sub={k?.byok_usage_daily ? `BYOK ${usd6(k.byok_usage_daily)}` : "pemakaian key ini"} />
          <Stat icon={BarChart3} label="Minggu / bulan ini" value={usd6(k?.usage_weekly)} sub={`bulan ini ${usd6(k?.usage_monthly)}`} />
          <Stat icon={MessageSquare} label="Request model gratis hari ini" value={fm ? `${fmt(fm.used)} / ${fmt(fm.limit)}` : "—"} sub={fm ? `sisa ${fmt(fm.remaining)}` : k?.is_free_tier ? "free tier" : ""} />
        </div>
      )}
      {k && (
        <p className="text-xs text-mute">Key <span className="font-mono">{k.label}</span> · total pemakaian {usd6(k.usage)}{k.limit != null ? ` · limit ${usd(k.limit)} (sisa ${usd6(k.limit_remaining)}${k.limit_reset ? `, reset ${k.limit_reset}` : ""})` : " · tanpa limit"}{k.is_free_tier ? " · free tier" : ""}</p>
      )}
      {!d.shared_server_key && (
        <div className="card p-4 space-y-3">
          <div className="flex items-center justify-between"><h3 className="text-sm font-medium">Activity OpenRouter (30 hari)</h3>
            {a?.available && <span className="text-xs text-mute tabular-nums">{usd6(a.totals.usage)} · {fmt(a.totals.requests)} req · {fmt(a.totals.prompt_tokens + a.totals.completion_tokens)} token</span>}</div>
          {a?.available ? (
            <>
              <CostBars rows={a.daily} />
              <div className="grid lg:grid-cols-2 gap-4">
                <div><p className="text-xs text-mute mb-2">Per model</p>
                  <Bars rows={a.by_model.slice(0, 12).map((m) => ({ ...m, tokens: m.prompt_tokens + m.completion_tokens, cost_usd: m.usage }))} total={a.totals.prompt_tokens + a.totals.completion_tokens} label={(r) => r.model} /></div>
                <div><p className="text-xs text-mute mb-2">Per provider</p>
                  <Bars rows={a.by_provider.map((m) => ({ ...m, tokens: m.prompt_tokens + m.completion_tokens, cost_usd: m.usage }))} total={a.totals.prompt_tokens + a.totals.completion_tokens} label={(r) => r.provider} /></div>
              </div>
              <ProvisioningForm has={d.has_provisioning_key} onSaved={() => setTick((x) => x + 1)} />
            </>
          ) : (
            <div className="space-y-2"><p className="text-xs text-mute">{a?.message}</p>
              {a?.reason === "needs_provisioning_key" && <ProvisioningForm has={false} onSaved={() => setTick((x) => x + 1)} />}</div>
          )}
        </div>
      )}
      <div className="card p-4">
        <h3 className="text-sm font-medium mb-1">Permintaan terakhir (data /generation OpenRouter)</h3>
        <p className="text-[11px] text-mute mb-3">Biaya dan token native persis seperti di halaman Activity OpenRouter. Data baru bisa muncul beberapa detik setelah permintaan selesai.</p>
        {!d.generations.length ? <p className="text-sm text-mute">Belum ada permintaan tercatat.</p> : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead className="text-mute text-left"><tr><th className="py-1.5 pr-3 font-normal">Waktu</th><th className="pr-3 font-normal">Fitur</th><th className="pr-3 font-normal">Model · provider</th><th className="pr-3 font-normal text-right">Token (in/out/reason)</th><th className="pr-3 font-normal text-right">Biaya</th><th className="font-normal text-right">Waktu gen.</th></tr></thead>
              <tbody>
                {d.generations.map((g) => {
                  const o = g.openrouter;
                  return (
                    <tr key={g.generation_id} className="border-t border-line">
                      <td className="py-1.5 pr-3 whitespace-nowrap">{new Date(o?.created_at || g.logged_at).toLocaleString("id-ID", { dateStyle: "short", timeStyle: "medium" })}</td>
                      <td className="pr-3 whitespace-nowrap">{PURPOSE[g.purpose] || g.purpose}</td>
                      <td className="pr-3"><span className="font-mono">{o?.model || g.fallback_model}</span>{o?.provider_name && <span className="text-mute"> · {o.provider_name}</span>}</td>
                      <td className="pr-3 text-right tabular-nums whitespace-nowrap">{o ? `${fmt(o.native_tokens_prompt ?? o.tokens_prompt)} / ${fmt(o.native_tokens_completion ?? o.tokens_completion)}${o.native_tokens_reasoning ? ` / ${fmt(o.native_tokens_reasoning)}` : ""}` : <span className="text-mute">menunggu…</span>}</td>
                      <td className="pr-3 text-right tabular-nums">{o ? usd6(o.total_cost) : usd6(g.fallback_cost)}</td>
                      <td className="text-right tabular-nums">{o?.generation_time != null ? `${(o.generation_time / 1000).toFixed(2)}s` : "—"}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}

export default function UsagePage() {
  const { toast } = useApp();
  const [days, setDays] = useState(30);
  const [d, setD] = useState(null);
  const [loading, setLoading] = useState(false);
  const load = () => {
    setLoading(true);
    api.get(`/api/settings/usage?days=${days}`).then(setD).catch((e) => toast(e.message, "error")).finally(() => setLoading(false));
  };
  useEffect(load, [days]);

  const p = d?.period, t = d?.totals;
  const ptotal = Number(p?.total_tokens || 0);
  return (
    <div className="h-full overflow-y-auto">
      <div className="max-w-5xl mx-auto px-4 py-6 space-y-5">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h1 className="text-2xl font-semibold tracking-tight flex items-center gap-2"><BarChart3 size={22} /> Usage Statistics</h1>
            <p className="text-sm text-mute mt-1">Saldo, biaya, dan aktivitas diambil langsung dari OpenRouter secara real-time, ditambah riwayat per fitur DEPAI.</p>
          </div>
          <div className="flex items-center gap-1">
            {[7, 30, 90].map((n) => <button key={n} onClick={() => setDays(n)} className={`h-8 px-3 rounded-full text-xs ${days === n ? "bg-ink text-bg" : "text-mute hover:bg-panel"}`}>{n} hari</button>)}
            <button className="icon-btn h-8 w-8" onClick={load} aria-label="Muat ulang">{loading ? <Loader2 size={14} className="animate-spin" /> : <RefreshCw size={14} />}</button>
          </div>
        </div>
        <OpenRouterLive />
        <h2 className="text-sm font-medium pt-2">Riwayat pemakaian di DEPAI</h2>
        {!d ? <div className="py-16 grid place-items-center"><Loader2 className="animate-spin text-mute" /></div> : (
          <>
            <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
              <Stat icon={MessageSquare} label={`Permintaan (${days} hari)`} value={fmt(p.requests)} sub={`${fmt(p.conversations)} percakapan · total ${fmt(t.requests)}`} />
              <Stat icon={Zap} label="Token" value={fmt(p.total_tokens)} sub={`prompt ${fmt(p.prompt_tokens)} · output ${fmt(p.completion_tokens)}`} />
              <Stat icon={Coins} label="Biaya" value={usd(p.cost_usd)} sub={`sepanjang waktu ${usd(t.cost_usd)}`} />
              <Stat icon={Clock} label="Rata-rata latensi" value={p.avg_latency_ms ? `${(p.avg_latency_ms / 1000).toFixed(1)} dtk` : "—"} sub="waktu respons model" />
            </div>
            <div className="card p-4">
              <h2 className="text-sm font-medium mb-3">Token per hari</h2>
              <DailyChart rows={d.daily} days={days} />
            </div>
            <div className="grid lg:grid-cols-2 gap-3">
              <div className="card p-4"><h2 className="text-sm font-medium mb-3">Per fitur</h2>
                <Bars rows={d.by_purpose} total={ptotal} label={(r) => PURPOSE[r.purpose] || r.purpose || "lainnya"} /></div>
              <div className="card p-4"><h2 className="text-sm font-medium mb-3">Per model</h2>
                <Bars rows={d.by_model} total={ptotal} label={(r) => r.model_id || "—"} /></div>
            </div>
            <div className="card p-4">
              <h2 className="text-sm font-medium mb-3">Aktivitas terbaru</h2>
              {!d.recent?.length ? <p className="text-sm text-mute">Belum ada aktivitas.</p> : (
                <div className="overflow-x-auto">
                  <table className="w-full text-xs">
                    <thead className="text-mute text-left"><tr><th className="py-1.5 pr-3 font-normal">Waktu</th><th className="pr-3 font-normal">Fitur</th><th className="pr-3 font-normal">Model</th><th className="pr-3 font-normal text-right">Token</th><th className="pr-3 font-normal text-right">Biaya</th><th className="font-normal text-right">Latensi</th></tr></thead>
                    <tbody>
                      {d.recent.map((r, i) => (
                        <tr key={i} className="border-t border-line">
                          <td className="py-1.5 pr-3 whitespace-nowrap">{new Date(r.created_at).toLocaleString("id-ID", { dateStyle: "short", timeStyle: "short" })}</td>
                          <td className="pr-3 whitespace-nowrap">{PURPOSE[r.purpose] || r.purpose || r.mode}</td>
                          <td className="pr-3 font-mono truncate max-w-[200px]">{r.model_id}</td>
                          <td className="pr-3 text-right tabular-nums">{fmt(r.total_tokens)}</td>
                          <td className="pr-3 text-right tabular-nums">{usd(r.cost_usd)}</td>
                          <td className="text-right tabular-nums">{r.latency_ms ? `${(r.latency_ms / 1000).toFixed(1)}s` : "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </>
        )}
      </div>
    </div>
  );
}
