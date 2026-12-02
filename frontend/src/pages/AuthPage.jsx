import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ArrowLeft, Loader2 } from "lucide-react";
import { api } from "../services/api";
import { useApp } from "../hooks/useApp";
import { Logo } from "../components/Logo";

export default function AuthPage({ mode }) {
  const isLogin = mode === "login";
  const { setUser } = useApp();
  const nav = useNavigate();
  const [form, setForm] = useState({ email: "", password: "", display_name: "" });
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));

  const submit = async (e) => {
    e.preventDefault();
    setErr(""); setBusy(true);
    try {
      const body = isLogin ? { email: form.email, password: form.password } : form;
      const d = await api.post(`/api/auth/${isLogin ? "login" : "register"}`, body);
      setUser(d.user);
      nav("/", { replace: true });
    } catch (e2) { setErr(e2.message); }
    finally { setBusy(false); }
  };

  return (
    <div className="min-h-full flex flex-col items-center justify-center px-4 py-10">
      <div className="w-full max-w-[380px]">
        <Link to="/" className="inline-flex items-center gap-1.5 text-sm text-mute hover:text-ink mb-6"><ArrowLeft size={15} /> Kembali ke beranda</Link>
        <div className="flex flex-col items-center text-center mb-8">
          <Logo className="h-20 w-20" />
          <h1 className="mt-4 text-2xl font-semibold tracking-tight">{isLogin ? "Masuk ke DEPAI" : "Buat akun DEPAI"}</h1>
          <p className="text-sm text-mute mt-1.5">Your Intelligence. Your Creation. Your DEPAI.</p>
        </div>
        <form onSubmit={submit} className="card p-5 space-y-4">
          {!isLogin && (
            <div><label className="label" htmlFor="name">Nama</label>
              <input id="name" className="input" value={form.display_name} onChange={set("display_name")} autoComplete="name" maxLength={80} /></div>
          )}
          <div><label className="label" htmlFor="email">Email</label>
            <input id="email" type="email" required className="input" value={form.email} onChange={set("email")} autoComplete="email" /></div>
          <div><label className="label" htmlFor="pw">Password</label>
            <input id="pw" type="password" required minLength={isLogin ? 1 : 8} className="input" value={form.password} onChange={set("password")} autoComplete={isLogin ? "current-password" : "new-password"} />
            {!isLogin && <p className="text-xs text-mute mt-1">Minimal 8 karakter, kombinasi huruf dan angka.</p>}</div>
          {err && <p className="text-sm text-danger" role="alert">{err}</p>}
          <button className="btn-primary w-full h-10" disabled={busy}>{busy && <Loader2 size={16} className="animate-spin" />}{isLogin ? "Masuk" : "Daftar"}</button>
        </form>
        <p className="text-sm text-center text-mute mt-5">
          {isLogin ? "Belum punya akun? " : "Sudah punya akun? "}
          <Link to={isLogin ? "/register" : "/login"} className="text-accent font-medium">{isLogin ? "Daftar" : "Masuk"}</Link>
        </p>
        <p className="text-[11px] text-center text-mute mt-10 tracking-wide">DEPAI AI — ONE PLATFORM. MULTIPLE MODELS. LIMITLESS CREATIVITY.</p>
      </div>
    </div>
  );
}
