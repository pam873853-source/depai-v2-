import { useEffect, useMemo, useState } from "react";
import { createPortal } from "react-dom";
import { NavLink, useNavigate, useParams } from "react-router-dom";
import { Boxes, Cpu, FolderKanban, Files, LogOut, MessageSquarePlus, MoreHorizontal, PanelLeftClose, Pencil, Pin, Search, Settings, ShieldCheck, Sparkles, Trash2, User, Radio, Github, Wrench, AppWindow, Code2, BarChart3, BookOpen, Rocket, SquareTerminal, Brain } from "lucide-react";
import { useMaintenance } from "../hooks/useMaintenance";
import { api } from "../services/api";
import { useApp } from "../hooks/useApp";
import { Wordmark } from "./Logo";
import { ConfirmDialog, PromptDialog } from "./Modal";
import { LINKS } from "../services/links";

function groupByDate(items) {
  const now = new Date();
  const startToday = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const day = 86400000;
  const groups = { Disematkan: [], "Hari ini": [], Kemarin: [], "7 hari terakhir": [], "30 hari terakhir": [], "Lebih lama": [] };
  for (const c of items) {
    const t = new Date(c.updated_at).getTime();
    if (c.is_pinned) groups.Disematkan.push(c);
    else if (t >= startToday) groups["Hari ini"].push(c);
    else if (t >= startToday - day) groups.Kemarin.push(c);
    else if (t >= startToday - 7 * day) groups["7 hari terakhir"].push(c);
    else if (t >= startToday - 30 * day) groups["30 hari terakhir"].push(c);
    else groups["Lebih lama"].push(c);
  }
  return Object.entries(groups).filter(([, v]) => v.length);
}

export default function Sidebar({ onClose, onNewChat }) {
  const { user, setUser, convVersion, refreshConversations, toast } = useApp();
  const mt = useMaintenance();
  const isAdmin = mt.admin; // diverifikasi server (header admin valid)
  const [items, setItems] = useState([]);
  const [q, setQ] = useState("");
  const [searching, setSearching] = useState(false);
  const [menu, setMenu] = useState(null);
  const [renaming, setRenaming] = useState(null);
  const [deleting, setDeleting] = useState(null);
  const nav = useNavigate();
  const { id: activeId } = useParams();

  useEffect(() => {
    const t = setTimeout(() => {
      api.get(`/api/conversations${q ? `?q=${encodeURIComponent(q)}` : ""}`).then((d) => setItems(d.items)).catch(() => {});
    }, q ? 250 : 0);
    return () => clearTimeout(t);
  }, [q, convVersion]);

  const groups = useMemo(() => groupByDate(items), [items]);
  const link = ({ isActive }) => `flex items-center gap-3 h-9 px-2.5 rounded-lg text-sm transition-colors ${isActive ? "bg-panel text-ink" : "text-mute hover:text-ink hover:bg-panel"}`;

  const newChat = () => { onNewChat?.(); nav("/"); onClose?.(); };
  const startDepai = (key) => { window.__depaiNextModel = key; newChat(); window.dispatchEvent(new CustomEvent("depai:model", { detail: key })); };

  return (
    <aside className="h-full w-[272px] flex flex-col bg-bg border-r border-line overflow-y-auto overscroll-contain">
      <div className="sticky top-0 z-10 bg-bg flex items-center justify-between px-3 pt-3 pb-2">
        <button onClick={newChat} className="px-1 rounded-lg focus-visible:ring-2 focus-visible:ring-accent/40"><Wordmark /></button>
        <button className="icon-btn" onClick={onClose} aria-label="Tutup sidebar"><PanelLeftClose size={18} /></button>
      </div>
      <nav className="px-2 space-y-0.5">
        <button onClick={newChat} className="w-full flex items-center gap-3 h-9 px-2.5 rounded-lg text-sm text-ink hover:bg-panel">
          <MessageSquarePlus size={17} /> New Chat
        </button>
        <button onClick={() => setSearching((s) => !s)} className={`w-full flex items-center gap-3 h-9 px-2.5 rounded-lg text-sm ${searching ? "bg-panel text-ink" : "text-mute hover:text-ink hover:bg-panel"}`}>
          <Search size={17} /> Search
        </button>
        {searching && (
          <div className="px-1 py-1">
            <input autoFocus className="input h-9" placeholder="Cari riwayat chat…" value={q} onChange={(e) => setQ(e.target.value)} />
          </div>
        )}
        <NavLink to="/models" className={link} onClick={onClose}><Boxes size={17} /> Explore Models</NavLink>
        <button onClick={() => startDepai("depai-v2")} className="w-full flex items-center gap-3 h-9 px-2.5 rounded-lg text-sm text-mute hover:text-ink hover:bg-panel">
          <Sparkles size={17} /> DEPAI V2
        </button>
        <button onClick={() => startDepai("depai-v2.0")} className="w-full flex items-center gap-3 h-9 px-2.5 rounded-lg text-sm text-mute hover:text-ink hover:bg-panel">
          <Cpu size={17} /> DEPAI V2.0
        </button>
        <NavLink to="/projects" className={link} onClick={onClose}><FolderKanban size={17} /> Projects</NavLink>
        <NavLink to="/files" className={link} onClick={onClose}><Files size={17} /> Files</NavLink>
        <NavLink to="/depai-studio" className={link} onClick={onClose}><Rocket size={17} className="text-accent" /> DEPAI Studio</NavLink>
        <NavLink to="/playground" className={link} onClick={onClose}><AppWindow size={17} /> AI Playground</NavLink>
        <NavLink to="/code-studio" className={link} onClick={onClose}><Code2 size={17} /> AI Code Studio</NavLink>
        <NavLink to="/terminal" className={link} onClick={onClose}><SquareTerminal size={17} /> Terminal AI</NavLink>
        <NavLink to="/memory" className={link} onClick={onClose}><Brain size={17} /> DEPAI Memory</NavLink>
        <NavLink to="/github" className={link} onClick={onClose}><Github size={17} /> GitHub</NavLink>
        <NavLink to="/usage" className={link} onClick={onClose}><BarChart3 size={17} /> Usage Statistics</NavLink>
        <NavLink to="/documentation" className={link} onClick={onClose}><BookOpen size={17} /> Documentation</NavLink>
      </nav>

      <div className="mt-3 px-3 text-[11px] font-medium uppercase tracking-wider text-mute">Chat History</div>
      <div className="flex-1 px-2 pb-2 mt-1">
        {groups.length === 0 && <p className="px-2.5 py-3 text-sm text-mute">{q ? "Tidak ada hasil." : "Belum ada percakapan."}</p>}
        {groups.map(([label, list]) => (
          <div key={label} className="mt-2">
            <div className="px-2.5 py-1 text-xs text-mute">{label}</div>
            {list.map((c) => (
              <div key={c.id} className={`group relative flex items-center rounded-lg ${activeId === c.id ? "bg-panel" : "hover:bg-panel"}`}>
                <button onClick={() => { nav(`/c/${c.id}`); onClose?.(); }} className="flex-1 min-w-0 text-left h-9 pl-2.5 pr-8 text-sm truncate">
                  {c.is_pinned && <Pin size={12} className="inline mr-1.5 text-accent" />}{c.title}
                </button>
                <button className="absolute right-1 icon-btn h-7 w-7 opacity-100 md:opacity-0 group-hover:opacity-100 focus:opacity-100" aria-label="Opsi chat"
                  onClick={(e) => {
                    if (menu?.c.id === c.id) { setMenu(null); return; }
                    const r = e.currentTarget.getBoundingClientRect();
                    const h = 124; // tinggi menu (3 item)
                    const top = r.bottom + h + 8 > window.innerHeight ? Math.max(8, r.top - h - 4) : r.bottom + 4;
                    setMenu({ c, top, left: Math.max(8, Math.min(r.right - 176, window.innerWidth - 184)) });
                  }}><MoreHorizontal size={16} /></button>
              </div>
            ))}
          </div>
        ))}
      </div>

      <div className="mt-auto border-t border-line p-2 space-y-0.5">
        <NavLink to="/admin" end className={link} onClick={onClose}><ShieldCheck size={17} /> Owner / Admin</NavLink>
        {isAdmin && (
          <NavLink to="/admin/maintenance" className={link} onClick={onClose}>
            <Wrench size={17} className="text-amber-500" /> <span className="flex-1">Maintenance</span>
            <span className={`h-2 w-2 rounded-full ${mt.enabled ? "bg-amber-500 animate-pulse" : "bg-emerald-500"}`} title={mt.enabled ? "Aktif" : "Nonaktif"} />
          </NavLink>
        )}
        <a href={LINKS.whatsapp} target="_blank" rel="noopener noreferrer" className={link({ isActive: false })} onClick={onClose}>
          <Radio size={17} className="text-[#25D366]" /> Saluran WhatsApp
        </a>
        <a href={LINKS.github} target="_blank" rel="noopener noreferrer" className={link({ isActive: false })} onClick={onClose}>
          <Github size={17} /> GitHub Developer
        </a>
        <NavLink to="/settings" className={link} onClick={onClose}><Settings size={17} /> Settings</NavLink>
        <div className="flex items-center">
          <NavLink to="/profile" className={(s) => link(s) + " flex-1 min-w-0"} onClick={onClose}>
            <span className="h-6 w-6 shrink-0 rounded-full bg-accent-soft text-accent grid place-items-center text-xs font-semibold">
              {(user?.display_name || user?.email || "?").slice(0, 1).toUpperCase()}
            </span>
            <span className="truncate">{user?.display_name || user?.email}</span>
          </NavLink>
          <button className="icon-btn" aria-label="Logout" title="Logout"
            onClick={async () => { await api.post("/api/auth/logout"); setUser(null); nav("/login"); }}><LogOut size={16} /></button>
        </div>
      </div>

      {menu && createPortal(
        // dirender di <body> supaya menu tidak terpotong oleh area scroll riwayat chat
        <div className="fixed inset-0 z-[60]" onClick={() => setMenu(null)} onContextMenu={(e) => { e.preventDefault(); setMenu(null); }}>
          <div role="menu" className="fixed card shadow-composer p-1 w-44" style={{ top: menu.top, left: menu.left }} onClick={(e) => e.stopPropagation()}>
            <button role="menuitem" className="w-full flex items-center gap-2 px-2.5 h-9 text-sm rounded-md hover:bg-panel" onClick={() => { setRenaming(menu.c); setMenu(null); }}><Pencil size={14} /> Ganti nama</button>
            <button role="menuitem" className="w-full flex items-center gap-2 px-2.5 h-9 text-sm rounded-md hover:bg-panel"
              onClick={async () => { const c = menu.c; setMenu(null); await api.patch(`/api/conversations/${c.id}`, { is_pinned: !c.is_pinned }); refreshConversations(); }}>
              <Pin size={14} /> {menu.c.is_pinned ? "Lepas sematan" : "Sematkan"}</button>
            <div className="my-1 border-t border-line" />
            <button role="menuitem" className="w-full flex items-center gap-2 px-2.5 h-9 text-sm rounded-md hover:bg-danger/10 text-danger" onClick={() => { setDeleting(menu.c); setMenu(null); }}><Trash2 size={14} /> Hapus chat</button>
          </div>
        </div>, document.body)}
      <PromptDialog open={!!renaming} title="Ganti nama chat" label="Judul" initial={renaming?.title || ""}
        onClose={() => setRenaming(null)}
        onSubmit={async (title) => { await api.patch(`/api/conversations/${renaming.id}`, { title }); refreshConversations(); toast("Nama chat diperbarui", "success"); }} />
      <ConfirmDialog open={!!deleting} title="Hapus chat?" danger confirmLabel="Hapus"
        message={`Percakapan "${deleting?.title}" beserta seluruh pesannya akan dihapus permanen.`}
        onClose={() => setDeleting(null)}
        onConfirm={async () => { await api.del(`/api/conversations/${deleting.id}`); refreshConversations(); if (activeId === deleting.id) nav("/"); toast("Chat dihapus"); }} />
    </aside>
  );
}
