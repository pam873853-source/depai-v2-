// Logo DEPAI — ikon anime bertema salju (camellia salju, kipas, biru es).
// Ganti gambar di /public/depai-logo.webp bila ingin memakai ikon lain.
export function Logo({ className = "h-7 w-7" }) {
  return (
    <img src="/depai-logo.webp" alt="DEPAI" draggable="false"
      className={`${className} shrink-0 rounded-full object-cover ring-1 ring-sky-200/60 shadow-[0_0_12px_rgba(125,170,255,0.35)] select-none`} />
  );
}

export function Wordmark() {
  return (
    <span className="flex items-center gap-2.5">
      <Logo className="h-8 w-8" />
      <span className="font-semibold tracking-tight text-[17px] bg-gradient-to-r from-sky-400 via-indigo-400 to-violet-400 bg-clip-text text-transparent">DEPAI</span>
    </span>
  );
}
