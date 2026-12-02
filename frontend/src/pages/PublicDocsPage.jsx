import { Link } from "react-router-dom";
import { ArrowLeft, LogIn } from "lucide-react";
import { Wordmark } from "../components/Logo";
import DocsPage from "./DocsPage";

// Dokumentasi yang bisa dibuka tanpa login (dari landing page).
export default function PublicDocsPage() {
  return (
    <div className="h-full overflow-y-auto">
      <header className="sticky top-0 z-30 border-b border-line/70 bg-bg/80 backdrop-blur">
        <div className="max-w-5xl mx-auto px-4 h-16 flex items-center gap-3">
          <Link to="/" aria-label="DEPAI beranda"><Wordmark /></Link>
          <Link to="/" className="hidden sm:inline-flex btn-ghost ml-2 text-mute"><ArrowLeft size={15} /> Beranda</Link>
          <div className="ml-auto flex items-center gap-2">
            <Link to="/login" className="btn-outline"><LogIn size={15} /> Masuk</Link>
            <Link to="/register" className="btn-primary hidden sm:inline-flex">Daftar gratis</Link>
          </div>
        </div>
      </header>
      <DocsPage isPublic />
    </div>
  );
}
