from app.services import knowledge as k


def test_needs_web_for_news_and_viral():
    for t in ("berita viral tiktok kasus pembunuhan berencana pelaku chelsea", "kasus pembulian yang lagi viral",
              "siapa presiden sekarang", "harga emas hari ini", "cari info gempa terbaru", "apa yang terjadi di 2026"):
        assert k.needs_web(t), t
    for t in ("halo", "apa kabar?", "buatkan kode login php", "jelaskan tata surya", "aku berencana belajar python",
              "```py\nprint(1)\n```"):
        assert not k.needs_web(t), t


def test_needs_detail_for_science():
    for t in ("jelaskan tata surya lengkap", "sebutkan nama black hole terbesar", "bintang terbesar di alam semesta apa",
              "apa itu lubang hitam?", "planet apa saja di tata surya"):
        assert k.needs_detail(t), t
    for t in ("halo", "buatkan kode login php", "terima kasih"):
        assert not k.needs_detail(t), t


def test_news_query():
    assert k.news_query("tolong kasus chelsea viral").endswith("berita terbaru")
    assert k.news_query("berita gempa") == "berita gempa"


def test_brief_requests():
    for t in ("jelasin singkat tentang tata surya", "ringkasnya apa itu black hole", "jelaskan dalam 3 kalimat soal bintang"):
        assert k.wants_brief(t) and not k.needs_detail(t), t
    assert not k.wants_brief("jelaskan tata surya lengkap")
