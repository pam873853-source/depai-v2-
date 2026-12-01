export function Logo({ className = "h-7 w-7" }) {
  return (
    <svg viewBox="0 0 32 32" className={className} aria-label="DEPAI" role="img">
      <rect width="32" height="32" rx="9" className="fill-ink" />
      <path d="M10 8h6.5a8 8 0 0 1 0 16H10z" fill="none" className="stroke-accent" strokeWidth="2.6" strokeLinejoin="round" />
      <circle cx="16.5" cy="16" r="2.3" className="fill-bg" />
    </svg>
  );
}

export function Wordmark() {
  return (
    <span className="flex items-center gap-2.5">
      <Logo />
      <span className="font-semibold tracking-tight text-[17px]">DEPAI</span>
    </span>
  );
}
