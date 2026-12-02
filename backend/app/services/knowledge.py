"""DEPAI "tahu segalanya": deteksi otomatis pertanyaan berita terkini & topik pengetahuan mendalam.

Tanpa panggilan AI (gratis, regex):
- needs_web(text)    → pertanyaan berita/viral/kasus terkini/harga/jadwal → jalankan pencarian web NYATA otomatis
                       walau pengguna tidak menyalakan Search Mode.
- needs_detail(text) → topik sains & pengetahuan (astronomi, tata surya, black hole, bintang, fisika, sejarah, dll.)
                       → jawaban lengkap & terstruktur (tidak dibatasi "jawaban singkat").
"""
from __future__ import annotations

import re

_NEWS = re.compile(
    r"\b(berita|beritanya|kabar terbaru|kabar terkini|news|terkini|terbaru|terupdate|update|viral|trending|fyp|heboh|ramai|rame|"
    r"tiktok|tik tok|twitter|instagram|netizen|"
    r"kasus|kasusnya|pelaku|tersangka|korban|polisi|polda|polres|ditangkap|penangkapan|sidang|vonis|divonis|dakwaan|"
    r"pembunuhan|dibunuh|pembunuhan berencana|perundungan|pembulian|bully|bullying|dibully|penganiayaan|kecelakaan|bencana|gempa|banjir|"
    r"hari ini|kemarin|semalam|minggu ini|bulan ini|tahun ini|baru-baru ini|"
    r"harga|kurs|saham|skor|klasemen|jadwal|hasil pertandingan|cuaca|pemilu|presiden sekarang|menteri sekarang|"
    r"rilis|launching)\b", re.I)
_YEAR = re.compile(r"\b20(2[4-9]|3\d)\b")
_SEARCH_VERB = re.compile(r"\b(cari(kan)?|carikan|googling|search|telusuri|cek di (web|internet|google))\b", re.I)

_DETAIL = re.compile(
    r"\b(planet|tata surya|solar system|matahari|bulan|merkurius|venus|bumi|mars|jupiter|yupiter|saturnus|uranus|neptunus|"
    r"pluto|planet kerdil|asteroid|komet|meteor|satelit|galaksi|bima sakti|milky way|andromeda|alam semesta|semesta|"
    r"universe|kosmos|kosmologi|big bang|black ?hole|lubang hitam|bintang|nebula|supernova|pulsar|quasar|kuasar|magnetar|"
    r"bintang neutron|katai putih|raksasa merah|tahun cahaya|light ?year|exoplanet|eksoplanet|materi gelap|dark matter|"
    r"energi gelap|dark energy|gravitasi|relativitas|astronomi|astrofisika|teleskop|nasa|james webb|hubble|rasi|konstelasi|"
    r"fisika|kimia|biologi|sejarah|geografi|evolusi|dinosaurus|atom|kuantum|quantum|dna|sel|vulkan|gunung berapi|"
    r"samudra|ekosistem|iklim|filsafat|ekonomi|psikologi|kedokteran|penyakit|anatomi)\b", re.I)
_ASK_MORE = re.compile(r"\b(apa|siapa|berapa|dimana|di mana|jelaskan|jelasin|terangkan|ceritakan|apa itu|apa saja|sebutkan|daftar|bagaimana|gimana|kenapa|mengapa|"
                       r"detail|lengkap|semua|macam|jenis|perbedaan|bedanya|fakta)\b", re.I)


def needs_web(text: str) -> bool:
    t = (text or "").strip()
    if not t or len(t) > 1500 or "```" in t:
        return False
    return bool(_NEWS.search(t) or _SEARCH_VERB.search(t) or _YEAR.search(t))


def needs_detail(text: str) -> bool:
    t = (text or "").strip()
    return bool(t) and bool(_DETAIL.search(t)) and (bool(_ASK_MORE.search(t)) or t.endswith("?"))


def news_query(text: str) -> str:
    """Query pencarian yang lebih tajam untuk berita (mis. tambahkan 'berita terbaru')."""
    t = re.sub(r"\s+", " ", (text or "")).strip()
    t = re.sub(r"^(tolong |coba |dong |kak |bro |depai,? )+", "", t, flags=re.I)
    return t if re.search(r"\b(berita|news)\b", t, re.I) else f"{t} berita terbaru"


NEWS_ADDENDUM = """
BERITA & PERISTIWA TERKINI (pencarian web otomatis):
- Kamu menerima HASIL PENCARIAN WEB NYATA bernomor [1], [2], dst. Jawab berdasarkan sumber itu dengan sitasi inline [1].
- Susun jawaban: ringkasan singkat → kronologi/fakta utama (siapa, apa, kapan, di mana) → status terbaru (mis. proses
  hukum) → tanggal sumber. Sebutkan bila berita masih berkembang atau sumber saling berbeda.
- Untuk kasus kriminal/perundungan: tulis faktual & netral, pakai istilah sesuai sumber ("diduga", "tersangka",
  "terdakwa") sampai ada putusan, hormati korban, dan hindari detail kekerasan yang vulgar.
- JANGAN mengarang nama, tanggal, atau kejadian yang tidak ada di sumber. Bila hasil kurang, katakan jujur dan sarankan
  kata kunci lain.
""".strip()

DETAIL_ADDENDUM = """
MODE PENGETAHUAN MENDALAM: pengguna ingin penjelasan lengkap (sains, astronomi, alam semesta, atau ilmu umum).
- Jelaskan seperti guru/ilmuwan yang asyik: lengkap, akurat, terstruktur dengan heading Markdown, poin, dan tabel bila
  cocok (mis. tabel planet: jarak dari Matahari, diameter, jumlah bulan, lama 1 hari/1 tahun, suhu).
- Sertakan angka & nama nyata. Contoh astronomi: planet Merkurius–Neptunus & planet kerdil (Pluto, Ceres, Eris, Haumea,
  Makemake); black hole terkenal (Sagittarius A*, M87*, TON 618, Cygnus X-1, Gaia BH1, Phoenix A); bintang
  (Matahari, Proxima Centauri, Sirius, Betelgeuse, Rigel, Vega, Polaris, UY Scuti, Stephenson 2-18, R136a1); galaksi
  (Bima Sakti, Andromeda, Triangulum, Awan Magellan); nebula (Orion, Kepiting, Pilar Penciptaan); jenis bintang &
  siklus hidupnya; struktur alam semesta (gugus, superklaster Laniakea, filamen kosmik).
- Bedakan fakta yang sudah pasti, perkiraan ilmiah, dan teori/hipotesis. Pakai satuan yang jelas (km, AU, tahun cahaya,
  massa Matahari). Tutup dengan 2-4 fakta menarik bila relevan.
""".strip()
