"""Crawler Google Maps untuk ulasan asli 21 Rumah Sakit Surabaya Timur.

Aturan utama:
- Idempoten & aditif: TIDAK ada TRUNCATE, memakai ON CONFLICT (source, source_id) DO NOTHING.
- source_id deterministik berbasis SHA-256 dari teks bersih.
- Urutkan ulasan ke "Terbaru" dan verifikasi urutan tanggal.
- Verifikasi judul tempat (h1) menggunakan aturan wajib/dilarang per rumah sakit.
- Deteksi blokir/CAPTCHA dan hentikan run secara aman.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import re
import sys
import time
import urllib.parse
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

_SRC_DIR = Path(__file__).resolve().parent
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from env_utils import get_db_config

WIB = timezone(timedelta(hours=7))
BASE_DIR = _SRC_DIR.parent

# Profil Chrome permanen: menyimpan cookie login Google agar crawler otomatis
# (12 jam) tetap dalam keadaan login tanpa perlu memasukkan password lagi.
DEFAULT_PROFILE_DIR = BASE_DIR / ".browser_profile"

# Daftar 21 RS Surabaya Timur beserta aturan verifikasi judul Google Maps
HOSPITALS: list[dict[str, Any]] = [
    {
        "name": "RSUD Dr. Soetomo",
        "query": "RSUD Dr Soetomo Surabaya ulasan",
        "must_contain": ["soetomo"],
        "must_not_contain": [],
    },
    {
        "name": "Siloam Hospitals Surabaya",
        "query": "Siloam Hospitals Surabaya Jl Raya Gubeng ulasan",
        "must_contain": ["siloam"],
        "must_not_contain": [],
    },
    {
        "name": "RS Jiwa Menur",
        "query": "RS Jiwa Menur Surabaya ulasan",
        # Google Maps menampilkan nama resmi "Rumah Sakit Menur Provinsi Jawa Timur"
        # (tanpa kata "jiwa"), sehingga verifikasi cukup memakai kata kunci "menur".
        "must_contain": ["menur"],
        "must_not_contain": [],
    },
    {
        "name": "RSIA Pura Raharja",
        "query": "RSIA Pura Raharja Surabaya ulasan",
        "must_contain": ["pura raharja"],
        "must_not_contain": [],
    },
    {
        "name": "RSIA Ferina",
        "query": "RSIA Ferina Surabaya ulasan",
        "must_contain": ["ferina"],
        "must_not_contain": [],
    },
    {
        "name": "RSUD Haji Provinsi Jawa Timur",
        "query": "RSUD Haji Provinsi Jawa Timur Surabaya ulasan",
        "must_contain": ["haji"],
        "must_not_contain": [],
    },
    {
        "name": "RS Premier Surabaya",
        "query": "RS Premier Surabaya Nginden ulasan",
        "must_contain": ["premier"],
        "must_not_contain": [],
    },
    {
        "name": "RS Gotong Royong",
        "query": "RS Gotong Royong Surabaya Medokan Semampir ulasan",
        "must_contain": ["gotong royong"],
        "must_not_contain": [],
    },
    {
        "name": "RS Onkologi Surabaya",
        "query": "RS Onkologi Surabaya ulasan",
        "must_contain": ["onkologi"],
        "must_not_contain": [],
    },
    {
        "name": "RSGM Nala Husada",
        "query": "RSGM Nala Husada Surabaya ulasan",
        "must_contain": ["nala husada"],
        "must_not_contain": [],
    },
    {
        "name": "RSIA Putri Surabaya",
        "query": "RSIA Putri Surabaya Arief Rahman Hakim ulasan",
        "must_contain": ["putri"],
        "must_not_contain": [],
    },
    {
        "name": "RS Universitas Airlangga (RSUA)",
        "query": "Rumah Sakit Universitas Airlangga Surabaya ulasan",
        "must_contain": ["airlangga"],
        "must_not_contain": ["gigi", "rsgm"],
    },
    {
        "name": "RS Mitra Keluarga Kenjeran",
        "query": "RS Mitra Keluarga Kenjeran Surabaya ulasan",
        "must_contain": ["mitra keluarga", "kenjeran"],
        "must_not_contain": [],
    },
    {
        "name": "RS Bedah Manyar Medical Centre",
        "query": "RS Bedah Manyar Medical Centre Surabaya ulasan",
        # Google Maps memakai nama resmi "Rumah Sakit Manyar Medical Centre"
        # (tanpa kata "bedah"), jadi verifikasi cukup "manyar" + "medical centre".
        "must_contain": ["manyar", "medical centre"],
        "must_not_contain": [],
    },
    {
        "name": "RSIA Kendangsari MERR",
        "query": "RSIA Kendangsari MERR Jl Dr Ir H Soekarno Surabaya ulasan",
        "must_contain": ["kendangsari", "merr"],
        "must_not_contain": [],
    },
    {
        "name": "RS Husada Utama",
        "query": "RS Husada Utama Surabaya ulasan",
        "must_contain": ["husada utama"],
        "must_not_contain": [],
    },
    {
        "name": "RSGM Universitas Airlangga",
        "query": "RSGM Universitas Airlangga Surabaya ulasan",
        "must_contain": ["airlangga", "gigi|rsgm"],
        "must_not_contain": [],
    },
    {
        "name": "RS Royal Surabaya",
        "query": "RS Royal Surabaya Rungkut Industri ulasan",
        "must_contain": ["royal"],
        "must_not_contain": [],
    },
    {
        "name": "RSIA Kendangsari",
        "query": "RSIA Kendangsari Jl Raya Kendangsari Surabaya ulasan",
        "must_contain": ["kendangsari"],
        "must_not_contain": ["merr"],
    },
    {
        "name": "RS UBAYA",
        "query": "Rumah Sakit Ubaya Surabaya Panjang Jiwo ulasan",
        "must_contain": ["ubaya"],
        "must_not_contain": [],
    },
    {
        "name": "RSUD Eka Candrarini",
        "query": "RSUD Eka Candrarini Surabaya ulasan",
        "must_contain": ["candrarini"],
        "must_not_contain": [],
    },
]


def normalize_title(title: str) -> str:
    """Normalisasi judul tempat: huruf kecil, tanpa tanda baca, 'rumah sakit' -> 'rs'."""
    text = (title or "").lower()
    text = re.sub(r"[^\w\s]", " ", text)
    text = re.sub(r"\brumah\s+sakit\b", "rs", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def verify_place_title(
    title: str, must_contain: list[str], must_not_contain: list[str]
) -> bool:
    """Memeriksa apakah judul tempat lolos aturan wajib/dilarang."""
    norm = normalize_title(title)
    if not norm:
        return False

    for token_group in must_contain:
        alternatives = [alt.strip().lower() for alt in token_group.split("|") if alt.strip()]
        if not any(alt in norm for alt in alternatives):
            return False

    for forbidden in must_not_contain:
        if forbidden.strip().lower() in norm:
            return False

    return True


def clean_review_text(raw: str) -> str:
    """Membersihkan teks ulasan: potong balasan RS, hapus penanda terjemahan, rapikan spasi."""
    text = raw or ""
    # Potong di penanda balasan pihak RS
    cut_match = re.search(r"kepada\s+yth\b", text, flags=re.IGNORECASE)
    if cut_match:
        text = text[: cut_match.start()]

    for marker in (
        "(Diterjemahkan oleh Google)",
        "(Translated by Google)",
        "(Asli)",
        "(Original)",
    ):
        text = text.replace(marker, " ")

    text = re.sub(r"\s+", " ", text).strip()
    return text


def make_source_id(hospital_name: str, author: str, clean_text: str) -> str:
    """Menghasilkan source_id deterministik (SHA-256 24 hex) dari teks bersih.

    Catatan keterbatasan: jika pengulas mengedit ulasannya, hash berubah sehingga
    tercatat sebagai baris baru.
    """
    payload = f"{hospital_name}|{author or ''}|{clean_text}".encode("utf-8")
    return "gmaps_" + hashlib.sha256(payload).hexdigest()[:24]


def parse_relative_date(text: str | None, today: date | None = None) -> date | None:
    """Mengubah teks tanggal relatif Google Maps (ID/EN) menjadi perkiraan tanggal absolut.

    Catatan resolusi: bulan = 30 hari, tahun = 365 hari (cocok untuk tren bulanan/kuartalan).
    Mengembalikan None jika tanggal tidak ditemukan atau tidak dikenali.
    """
    if not text:
        return None
    ref = today or datetime.now(WIB).date()
    s = text.strip().lower()
    s = re.sub(r"^(diedit|edited)\s+", "", s).strip()

    if any(k in s for k in ("baru saja", "just now", "hari ini", "today")):
        return ref
    if any(k in s for k in ("kemarin", "yesterday")):
        return ref - timedelta(days=1)

    # Bentuk tanpa angka Bahasa Indonesia: sedetik, semenit, sejam, sehari, seminggu, sebulan, setahun
    id_singular = {
        r"\b(sedetik|semenit|sejam)\b": 0,
        r"\bsehari\b": 1,
        r"\bseminggu\b": 7,
        r"\bsebulan\b": 30,
        r"\bsetahun\b": 365,
    }
    for pattern, days in id_singular.items():
        if re.search(pattern, s):
            return ref - timedelta(days=days)

    # Bentuk tanpa angka Bahasa Inggris: a second/minute/hour/day/week/month/year ago
    en_singular = {
        r"\b(a|an)\s+(second|minute|hour)\b": 0,
        r"\b(a|an)\s+day\b": 1,
        r"\b(a|an)\s+week\b": 7,
        r"\b(a|an)\s+month\b": 30,
        r"\b(a|an)\s+year\b": 365,
    }
    for pattern, days in en_singular.items():
        if re.search(pattern, s):
            return ref - timedelta(days=days)

    # Bentuk dengan angka (ID & EN)
    m = re.search(
        r"(\d+)\s+(detik|menit|jam|hari|minggu|bulan|tahun|seconds?|minutes?|hours?|days?|weeks?|months?|years?)",
        s,
    )
    if not m:
        return None

    qty = int(m.group(1))
    unit = m.group(2)
    if unit.startswith(("detik", "menit", "jam", "second", "minute", "hour")):
        return ref
    if unit.startswith(("hari", "day")):
        return ref - timedelta(days=qty)
    if unit.startswith(("minggu", "week")):
        return ref - timedelta(days=qty * 7)
    if unit.startswith(("bulan", "month")):
        return ref - timedelta(days=qty * 30)
    if unit.startswith(("tahun", "year")):
        return ref - timedelta(days=qty * 365)
    return None


def _is_blocked(page: Any) -> bool:
    """Deteksi halaman blokir, CAPTCHA, unusual traffic, atau consent wall Google."""
    url = (page.url or "").lower()
    if "/sorry/" in url or "consent.google.com" in url:
        return True
    try:
        body_text = (page.inner_text("body") or "").lower()
        for signal in (
            "unusual traffic",
            "lalu lintas tidak biasa",
            "our systems have detected",
            "recaptcha",
        ):
            if signal in body_text:
                return True
    except Exception:
        pass
    return False


def _click_reviews_tab(page: Any, attempts: int = 3) -> bool:
    """Mencoba mengklik tab Ulasan / Reviews (dengan penantian & retry).

    Panel tab kadang belum ter-render beberapa detik setelah halaman tempat
    terbuka (terutama pada koneksi lambat), sehingga perlu menunggu elemen
    muncul lalu mencoba klik ulang bila klik pertama tidak mengubah panel.
    """
    selectors = [
        'button[role="tab"]:has-text("Ulasan")',
        'button[role="tab"]:has-text("Reviews")',
        'button[aria-label*="Ulasan"]',
        'button[aria-label*="Reviews"]',
        'button:has-text("Ulasan")',
        'button:has-text("Reviews")',
    ]

    for attempt in range(attempts):
        # Tunggu sampai salah satu selector muncul (maks ~6 detik per percobaan)
        found = False
        for _ in range(12):
            for sel in selectors:
                if page.locator(sel).count() > 0:
                    found = True
                    break
            if found:
                break
            page.wait_for_timeout(500)

        for sel in selectors:
            loc = page.locator(sel)
            if loc.count() == 0:
                continue
            try:
                loc.first.scroll_into_view_if_needed(timeout=3000)
            except Exception:
                pass
            try:
                loc.first.click(timeout=6000)
            except Exception:
                try:
                    loc.first.click(timeout=3000, force=True)
                except Exception:
                    continue
            page.wait_for_timeout(1800)
            # Panel ulasan dianggap terbuka bila ada kartu ulasan atau
            # tombol urutkan/kolom ulasan muncul.
            if (
                page.locator("div.jftiEf").count() > 0
                or page.locator('button[aria-label*="Urutkan"]').count() > 0
                or page.locator('button[aria-label*="Sort"]').count() > 0
            ):
                return True

        page.wait_for_timeout(1500)

    return False


def _get_place_title(page: Any) -> str:
    """Mengambil judul tempat SEBELUM tab Ulasan diklik.

    Penting: setelah tab "Ulasan" aktif, elemen h1 dihapus dari DOM Google Maps,
    sehingga pembacaan h1 harus dilakukan lebih dulu. Fallback ke document.title
    (format "... - Google Maps") bila h1 tidak ada.
    """
    try:
        h1 = page.locator("h1")
        for i in range(h1.count()):
            text = (h1.nth(i).inner_text() or "").strip()
            if text:
                return text
    except Exception:
        pass
    try:
        title = (page.title() or "").strip()
        return re.sub(r"\s*-\s*Google Maps\s*$", "", title)
    except Exception:
        return ""


def _profile_in_use(profile_dir: Path) -> bool:
    """Mendeteksi apakah folder profil sedang dipakai proses Chrome lain.

    Chrome menulis `SingletonLock` di dalam folder profil selama profil aktif.
    Kalau crawler mencoba membuka profil yang sama secara bersamaan, Chrome akan
    gagal start. Deteksi ini memberi pesan yang jelas alih-alih error Playwright.
    """
    if not profile_dir.exists():
        return False
    for lock_name in ("SingletonLock", "SingletonCookie", "SingletonSocket"):
        if (profile_dir / lock_name).exists():
            return True
    return False


def _is_login_wall(page: Any) -> bool:
    """Mendeteksi overlay 'Login untuk menikmati fitur terbaik dari Google Maps'.

    PENTING: `div.z2ybue` SELALU ada di halaman Google Maps dengan teks kosong,
    jadi elemen itu TIDAK boleh dipakai sebagai penanda. Deteksi harus berbasis
    teks overlay yang sebenarnya, kalau tidak hasilnya false positive (pernah
    terjadi: login sukses tapi tetap dianggap "login wall").
    """
    markers = [
        'text="Login untuk menikmati fitur terbaik"',
        'text="Sign in to enjoy the best"',
        'text="Log in to enjoy the best"',
    ]
    for sel in markers:
        try:
            loc = page.locator(sel)
            if loc.count() > 0:
                # Pastikan teksnya benar-benar ada (bukan elemen kosong).
                if (loc.first.inner_text() or "").strip():
                    return True
        except Exception:
            continue
    return False


def _dismiss_login_wall(page: Any) -> None:
    """Menutup overlay login (tombol X) agar crawl bisa lanjut ke RS berikutnya."""
    for sel in [
        'button[aria-label="Tutup"]',
        'button[aria-label="Close"]',
        'button[jsaction*="pane.wfvdle"]',
    ]:
        try:
            loc = page.locator(sel)
            if loc.count() > 0:
                loc.first.click(timeout=2000)
                page.wait_for_timeout(600)
                return
        except Exception:
            continue
    try:
        page.keyboard.press("Escape")
    except Exception:
        pass


def _card_dates(page: Any, n: int = 8) -> list[str]:
    """Mengambil teks tanggal relatif dari n kartu ulasan teratas."""
    try:
        return page.evaluate(
            """(n) => [...document.querySelectorAll('div.jftiEf')].slice(0, n).map(c => {
                const ds = c.querySelectorAll('span.rsqaWe, span.rsqa2e, span.xRkPPb');
                for (const d of ds) {
                    const t = (d.innerText || '').trim();
                    if (/lalu|ago|kemarin|hari ini|today|sebulan|setahun|bulan|minggu|hari/i.test(t)) {
                        return t;
                    }
                }
                return '';
            })""",
            n,
        )
    except Exception:
        return []


def _dates_descending(texts: list[str]) -> bool:
    """Memeriksa apakah teks tanggal relatif tersusun dari terbaru ke terlama."""
    today = datetime.now(WIB).date()
    parsed = [parse_relative_date(t, today=today) for t in texts]
    parsed = [d for d in parsed if d]
    if len(parsed) < 2:
        return True
    # Izinkan sedikit noise: minimal 70% pasangan berurutan tidak menaik.
    ok = 0
    total = 0
    for a, b in zip(parsed, parsed[1:]):
        total += 1
        if a >= b:
            ok += 1
    return total > 0 and (ok / total) >= 0.7


def _panel_box(page: Any) -> dict[str, float] | None:
    """Bounding box panel daftar ulasan yang benar-benar bisa digulir.

    Google Maps memakai beberapa `div.m6QErb`; yang relevan adalah yang berisi
    kartu `div.jftiEf` DAN punya scrollHeight > clientHeight. Ada juga wrapper
    full-screen selebar 1366px yang TIDAK boleh dipakai (mouse wheel di situ
    jatuh ke peta, bukan ke daftar).
    """
    try:
        return page.evaluate(
            """() => {
                const els = [...document.querySelectorAll('div.m6QErb')];
                const cands = els.filter(e =>
                    e.querySelectorAll('div.jftiEf').length > 0 &&
                    e.scrollHeight > e.clientHeight + 100 &&
                    e.getBoundingClientRect().width < 900);
                if (!cands.length) return null;
                cands.sort((a, b) => b.scrollHeight - a.scrollHeight);
                const r = cands[0].getBoundingClientRect();
                return {x: r.x, y: r.y, w: r.width, h: r.height};
            }"""
        )
    except Exception:
        return None


def _open_reviews_panel(page: Any) -> bool:
    """Membuka panel daftar ulasan lewat tombol `Ulasan lainnya (N)`.

    Tombol ini hanya ada di panel ringkasan tempat dan HILANG setelah tab
    "Ulasan" diklik. Jadi harus diklik lebih dulu, sebelum sortir dan sebelum
    memuat kartu.

    Mengembalikan True bila panel berhasil dibuka (atau sudah terbuka).
    """
    more_sels = [
        'button[aria-label*="Ulasan lainnya"]',
        'button[aria-label*="More reviews"]',
        'button[aria-label*="Other reviews"]',
    ]
    for sel in more_sels:
        try:
            loc = page.locator(sel)
            if loc.count() == 0:
                continue
            label = loc.first.get_attribute("aria-label") or ""
            print(f"  [LIST] Klik '{label}'")
            loc.first.click(timeout=8000)
            page.wait_for_timeout(4500)
            return True
        except Exception:
            continue

    # Fallback: panel mungkin sudah terbuka (mis. URL /place/... langsung).
    if page.locator("div.jftiEf").count() > 0:
        return True

    # Fallback terakhir: klik tab Ulasan.
    return _click_reviews_tab(page)


def _load_cards(page: Any, target: int, max_rounds: int = 60) -> int:
    """Memuat kartu ulasan sampai `target` dengan MOUSE WHEEL di panel kiri.

    Ini satu-satunya metode yang TERBUKTI menambah kartu. `scrollTop` dan
    `scroll_into_view` tidak memicu lazy-load Google Maps. Panel dicari lewat
    `_panel_box()` yang memfilter wrapper full-screen selebar layar (wheel di
    wrapper itu jatuh ke peta, bukan ke daftar ulasan).

    CATATAN PENTING: lazy-load hanya bekerja pada mode HEADED. Di headless
    Google berhenti di 8 kartu walau di-wheel berkali-kali.
    """
    count = page.locator("div.jftiEf").count()
    if target and count >= target:
        return count

    box = _panel_box(page)
    if box is None:
        print("  [LIST] Panel scroll ulasan tidak ditemukan.")
        return count

    def _move_mouse() -> None:
        b = _panel_box(page)
        if b:
            page.mouse.move(
                b["x"] + min(40, b["w"] * 0.1),
                b["y"] + b["h"] * 0.6,
            )

    _move_mouse()
    page.wait_for_timeout(300)

    stagnant = 0
    for _ in range(max_rounds):
        if target and count >= target:
            break
        # Delta besar (2400 px) memuat ~1 batch per 1–2 putaran, jauh lebih
        # cepat daripada 800 px yang butuh ~3 putaran per batch.
        page.mouse.wheel(0, 2400)
        page.wait_for_timeout(700)
        new_count = page.locator("div.jftiEf").count()
        if new_count != count:
            stagnant = 0
            count = new_count
            _move_mouse()
        else:
            stagnant += 1
            if stagnant >= 8:
                break

    return count


def _expand_review_list(page: Any, target: int, max_rounds: int = 60) -> int:
    """Buka panel ulasan lalu muat kartu sampai `target` (kompatibilitas lama)."""
    _open_reviews_panel(page)
    return _load_cards(page, target, max_rounds=max_rounds)


def _sort_by_newest(page: Any, attempts: int = 3) -> bool:
    """Mengklik tombol Urutkan/Sort lalu memilih Terbaru/Newest (dengan retry).

    Dibuat tahan-gagal: tombol sort kadang belum ter-render saat panel ulasan
    baru dibuka, dan menu dropdown butuh waktu muncul. Tanpa retry, RS pertama
    sering gagal ter-sort sehingga urutan ulasan bukan "Terbaru".
    """
    sort_selectors = [
        'button[aria-label*="Urutkan"]',
        'button[aria-label*="Sort"]',
        'button[data-value="Sort"]',
        'button:has-text("Urutkan")',
        'button:has-text("Sort")',
    ]
    newest_sel = (
        'div[role="menuitemradio"]:has-text("Terbaru"), '
        'div[role="menuitemradio"]:has-text("Newest")'
    )

    for _attempt in range(attempts):
        btn = None
        for sel in sort_selectors:
            loc = page.locator(sel)
            if loc.count() > 0:
                btn = loc.first
                break

        if btn is None:
            page.wait_for_timeout(1200)
            continue

        try:
            btn.click(timeout=6000)
        except Exception:
            page.wait_for_timeout(1000)
            continue

        # Tunggu menu dropdown benar-benar muncul (maks ~3 detik)
        newest = page.locator(newest_sel)
        for _ in range(10):
            if newest.count() > 0:
                break
            page.wait_for_timeout(300)

        if newest.count() == 0:
            try:
                page.keyboard.press("Escape")
            except Exception:
                pass
            page.wait_for_timeout(600)
            continue

        try:
            newest.first.click(timeout=6000)
        except Exception:
            page.wait_for_timeout(600)
            continue

        page.wait_for_timeout(2500)

        # VERIFIKASI: chip sortir TIDAK berubah teksnya di UI Google Maps versi
        # sekarang (tetap "Urutkan ulasan" walau sudah Terbaru). Jadi verifikasi
        # berbasis chip tidak bisa dipakai. Yang andal adalah memeriksa urutan
        # tanggal kartu: kalau kartu teratas lebih baru dari kartu berikutnya,
        # sortir berhasil.
        try:
            dates_top = _card_dates(page, 6)
            if len(dates_top) >= 2:
                if _dates_descending(dates_top):
                    return True
                page.wait_for_timeout(1800)
                continue
        except Exception:
            pass
        return True

    return False


def _extract_card_reviews(page: Any, hospital_name: str, limit: int | None) -> list[dict[str, Any]]:
    """Mengekstrak ulasan dari kartu div.jftiEf (menghindari teks balasan pemilik di .CDe7pd)."""
    cards = page.locator("div.jftiEf")
    total_cards = cards.count()
    max_cards = min(total_cards, limit) if limit else total_cards
    today = datetime.now(WIB).date()
    extracted: list[dict[str, Any]] = []

    for idx in range(max_cards):
        card = cards.nth(idx)
        try:
            more_btn = card.locator('button:has-text("Lainnya"), button:has-text("More")')
            if more_btn.count() > 0:
                try:
                    more_btn.first.click(timeout=1000)
                    page.wait_for_timeout(150)
                except Exception:
                    pass

            author = ""
            author_loc = card.locator(".d4r55")
            if author_loc.count() > 0:
                author = (author_loc.first.inner_text() or "").strip()

            rating = None
            star_loc = card.locator("span.kvMYJc")
            if star_loc.count() > 0:
                aria = star_loc.first.get_attribute("aria-label") or ""
                m_star = re.search(r"([1-5])", aria)
                if m_star:
                    rating = int(m_star.group(1))

            # Ambil .wiI7pd yang BUKAN di dalam .CDe7pd (balasan pemilik)
            raw_text = card.evaluate(
                """(el) => {
                    const spans = el.querySelectorAll('.wiI7pd');
                    for (const sp of spans) {
                        if (!sp.closest('.CDe7pd')) {
                            return sp.innerText || '';
                        }
                    }
                    return '';
                }"""
            )
            clean_text = clean_review_text(raw_text)

            rel_date_text = ""
            # Tanggal ulasan harus diambil dari span yang BUKAN bagian dari
            # balasan pemilik (.CDe7pd), karena balasan punya tanggal sendiri
            # (span.DZSIDd) yang lebih baru dan bisa salah terbaca sebagai
            # tanggal ulasan.
            try:
                rel_date_text = card.evaluate(
                    """(el) => {
                        const spans = el.querySelectorAll('span.rsqaWe, span.rsqa2e, span.xRkPPb');
                        for (const sp of spans) {
                            if (sp.closest('.CDe7pd')) continue;
                            const t = (sp.innerText || '').trim();
                            if (/lalu|ago|kemarin|yesterday|hari ini|today|baru saja|just now|sebulan|setahun|bulan|minggu|hari/i.test(t)) {
                                return t;
                            }
                        }
                        return '';
                    }"""
                ) or ""
            except Exception:
                rel_date_text = ""
            review_date = parse_relative_date(rel_date_text, today=today)

            extracted.append(
                {
                    "author": author,
                    "rating": rating,
                    "text_raw": clean_text,
                    "review_date": review_date,
                    "rel_date_text": rel_date_text,
                }
            )
        except Exception:
            continue

    return extracted


def run_crawl(
    limit_per_hospital: int | None = None,
    headless: bool = False,
    profile_dir: Path | str | None = None,
    expand_full_list: bool = True,
) -> dict[str, Any]:
    """Menjalankan crawling seluruh 21 RS dan menyimpan ulasan baru secara aditif ke PostgreSQL.

    `headless`: DEFAULT `False` (headed). Ini BUKAN pilihan estetika — hasil uji
    nyata menunjukkan Google Maps hanya memuat 8 kartu dan MENOLAK lazy-load
    tambahan saat headless, sedangkan pada headed daftar bisa dimuat sampai
    30/140+ kartu. Karena syarat "ulasan dasar diambil dari yang TERBARU",
    headed adalah satu-satunya mode yang memenuhi syarat tersebut.
    Jendela digeser ke luar layar agar tidak mengganggu.

    `profile_dir`: folder profil Chrome permanen yang menyimpan cookie login
    Google (akun Google Anda sendiri). Cookie ini juga menstabilkan sortir.

    `expand_full_list`: klik tombol "Ulasan lainnya (N)" lalu gulir dengan mouse
    wheel untuk memuat daftar penuh sebelum ekstraksi.
    """
    import psycopg2
    from playwright.sync_api import sync_playwright

    profile_path = Path(profile_dir) if profile_dir else DEFAULT_PROFILE_DIR
    use_profile = profile_path is not None and (
        profile_path.exists() or profile_dir is not None
    )

    started_at = datetime.now(WIB).isoformat()
    crawl_run_id = str(uuid.uuid4())
    per_hospital: dict[str, dict[str, int]] = {}
    errors: list[str] = []
    total_found = 0
    total_inserted = 0
    total_skipped = 0

    conn = psycopg2.connect(**get_db_config())
    conn.autocommit = False

    try:
        with sync_playwright() as p:
            # Pada mode headed, jendela digeser keluar layar agar tidak mengganggu
            # pengguna saat crawl otomatis berjalan (mis. dijadwalkan n8n).
            launch_args: list[str] = []
            if not headless:
                launch_args = ["--window-position=-2400,-2400", "--window-size=1400,950"]

            # PENTING: jangan set user_agent kustom. Uji A/B menunjukkan UA palsu
            # ("Chrome/124") membuat Google Maps membatasi daftar ulasan menjadi
            # 5 kartu saja, sedangkan UA asli browser Playwright memuat 8+ kartu.
            if use_profile:
                if _profile_in_use(profile_path):
                    raise RuntimeError(
                        f"Folder profil {profile_path} sedang dipakai Chrome lain. "
                        "Tutup Chrome yang memakai profil tersebut lalu jalankan ulang."
                    )
                profile_path.mkdir(parents=True, exist_ok=True)
                print(f"[AUTH] Memakai profil Chrome: {profile_path}")
                context = p.chromium.launch_persistent_context(
                    user_data_dir=str(profile_path),
                    headless=headless,
                    args=launch_args,
                    locale="id-ID",
                    viewport={"width": 1366, "height": 900},
                )
                browser = None
            else:
                browser = p.chromium.launch(headless=headless, args=launch_args)
                context = browser.new_context(
                    locale="id-ID",
                    viewport={"width": 1366, "height": 900},
                )
            page = context.new_page()

            for idx, hosp in enumerate(HOSPITALS, start=1):
                h_name = hosp["name"]
                per_hospital[h_name] = {"found": 0, "inserted": 0}
                url = "https://www.google.com/maps/search/" + urllib.parse.quote_plus(hosp["query"])
                print(f"[{idx}/{len(HOSPITALS)}] Memproses {h_name} ...")

                try:
                    page.goto(url, wait_until="domcontentloaded", timeout=30000)
                    page.wait_for_timeout(3000)

                    if _is_blocked(page):
                        msg = f"blocked: Google meminta verifikasi/CAPTCHA saat membuka {h_name}"
                        print(f"  [STOP] {msg}")
                        errors.append(msg)
                        break

                    if _is_login_wall(page):
                        print("  [INFO] Menutup overlay login Google Maps...")
                        _dismiss_login_wall(page)

                    # Judul tempat WAJIB dibaca sebelum tab Ulasan diklik (h1 hilang setelahnya).
                    place_title = _get_place_title(page)

                    # Bila halaman masih berupa DAFTAR hasil pencarian (tidak ada elemen h1
                    # dan ada kartu hasil), pilih kartu yang lolos aturan judul lebih dulu.
                    # Deteksi memakai keberadaan elemen h1 (bukan string judul), karena
                    # document.title tetap terisi walau halaman masih berupa daftar.
                    cards_link = page.locator("a.hfpxzc")
                    has_h1 = page.locator("h1").count() > 0
                    is_list_page = (not has_h1) and cards_link.count() > 0

                    if is_list_page:
                        clicked_candidate = False
                        for c_idx in range(cards_link.count()):
                            label = cards_link.nth(c_idx).get_attribute("aria-label") or ""
                            if verify_place_title(
                                label, hosp["must_contain"], hosp["must_not_contain"]
                            ):
                                cards_link.nth(c_idx).click(timeout=8000)
                                page.wait_for_timeout(3000)
                                clicked_candidate = True
                                break
                        if not clicked_candidate:
                            msg = f"place_not_found: Tidak ada kandidat kartu lolos aturan judul untuk {h_name}"
                            print(f"  [WARN] {msg}")
                            errors.append(msg)
                            continue
                        # Setelah memilih kandidat dari daftar, judul tempat berubah
                        place_title = _get_place_title(page)

                    # Verifikasi judul tempat sesuai Aturan G (dibaca sebelum tab Ulasan)
                    if not verify_place_title(
                        place_title, hosp["must_contain"], hosp["must_not_contain"]
                    ):
                        msg = f"title_mismatch: {h_name} membuka '{place_title}'"
                        print(f"  [SKIP] {msg}")
                        errors.append(msg)
                        continue

                    # 1) Buka panel daftar ulasan lewat tombol `Ulasan lainnya (N)`.
                    #    Tombol ini HILANG setelah tab Ulasan diklik, jadi harus
                    #    diklik lebih dulu.
                    target = limit_per_hospital or 20
                    if expand_full_list:
                        before = page.locator("div.jftiEf").count()
                        _open_reviews_panel(page)
                        print(f"  [LIST] Panel terbuka: {before} -> {page.locator('div.jftiEf').count()} kartu")
                    else:
                        _click_reviews_tab(page)

                    # 2) Sortir "Terbaru" SEBELUM memuat banyak kartu.
                    #    Alasannya: Google me-reset daftar saat sortir berubah,
                    #    jadi menyortir setelah memuat 100 kartu akan membuang
                    #    hasil muat tersebut.
                    sorted_ok = _sort_by_newest(page)
                    if sorted_ok:
                        print("  [SORT] Terbaru terverifikasi (tanggal menurun).")
                    else:
                        print(f"  [WARN] Sortir Terbaru gagal diverifikasi untuk {h_name}.")

                    # 3) Muat kartu sampai `target` (mouse wheel di panel kiri).
                    #    Muat LEBIH BANYAK dari `target` karena sebagian kartu
                    #    berisi rating saja tanpa teks (akan difilter saat ekstraksi).
                    if expand_full_list:
                        over_target = int(target * 2.5) + 10 if limit_per_hospital else target
                        loaded = _load_cards(page, over_target)
                        print(f"  [LIST] Kartu termuat: {loaded} (target ekstraksi {target})")

                    # 4) Pastikan sortir masih berlaku setelah kartu bertambah.
                    if expand_full_list:
                        ds = _card_dates(page, 8)
                        if ds and not _dates_descending(ds):
                            print("  [SORT] Urutan berubah setelah muat; menyortir ulang.")
                            if _sort_by_newest(page):
                                print("  [SORT] Terbaru terverifikasi ulang.")

                    # Catatan: pemuatan kartu sudah ditangani `_expand_review_list`
                    # (mouse wheel di panel kiri). Loop scroll lama dihapus karena
                    # `scrollTop`/`scroll_into_view` TERBUKTI tidak menambah kartu.
                    # Ekstrak SEMUA kartu yang termuat (bukan hanya `limit`
                    # pertama), karena banyak kartu berisi rating saja tanpa
                    # teks dan akan tersaring. Setelah disaring, baru diambil
                    # `limit` teratas.
                    raw_cards = _extract_card_reviews(page, h_name, None)

                    # Rapikan urutan secara lokal: terbaru lebih dulu.
                    raw_cards.sort(
                        key=lambda r: (r.get("review_date") or date.min),
                        reverse=True,
                    )

                    valid_reviews = [r for r in raw_cards if len(r["text_raw"]) > 8]
                    if limit_per_hospital:
                        valid_reviews = valid_reviews[:limit_per_hospital]
                    inserted_here = 0
                    with conn.cursor() as cur:
                        for rev in valid_reviews:
                            sid = make_source_id(h_name, rev["author"], rev["text_raw"])
                            cur.execute(
                                """
                                INSERT INTO analytics.raw_posts
                                    (source, source_id, hospital_name, author, rating, review_date, text_raw, crawl_run_id)
                                VALUES
                                    ('google_maps', %s, %s, %s, %s, %s, %s, %s)
                                ON CONFLICT (source, source_id) DO NOTHING
                                """,
                                (
                                    sid,
                                    h_name,
                                    rev["author"] or None,
                                    rev["rating"],
                                    rev["review_date"],
                                    rev["text_raw"],
                                    crawl_run_id,
                                ),
                            )
                            if cur.rowcount == 1:
                                inserted_here += 1
                    conn.commit()

                    found_here = len(valid_reviews)
                    skipped_here = found_here - inserted_here
                    per_hospital[h_name] = {"found": found_here, "inserted": inserted_here}
                    total_found += found_here
                    total_inserted += inserted_here
                    total_skipped += skipped_here
                    print(
                        f"  -> {h_name}: ditemukan={found_here}, inserted={inserted_here}, dilewati={skipped_here}"
                    )

                except Exception as exc:
                    conn.rollback()
                    msg = f"error ({h_name}): {exc}"
                    print(f"  [ERROR] {msg}")
                    errors.append(msg)

                if idx < len(HOSPITALS):
                    time.sleep(random.uniform(3.0, 5.0))

            context.close()
            if browser is not None:
                browser.close()
    finally:
        conn.close()

    finished_at = datetime.now(WIB).isoformat()
    summary = {
        "started_at": started_at,
        "finished_at": finished_at,
        "per_hospital": per_hospital,
        "total_found": total_found,
        "total_inserted": total_inserted,
        "total_skipped": total_skipped,
        "errors": errors,
    }
    print(
        f"SELESAI: total_found={total_found}, total_inserted={total_inserted}, "
        f"total_skipped={total_skipped}, errors={len(errors)}"
    )
    return summary


def _find_chrome_exe() -> str | None:
    """Mencari chrome.exe yang terpasang (bukan Chromium Playwright)."""
    candidates = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Chrome/Application/chrome.exe",
    ]
    for c in candidates:
        p = Path(c)
        if p.exists():
            return str(p)
    return None


def login_google_maps(
    profile_dir: Path | str | None = None,
    timeout_sec: int = 900,
    email: str | None = None,
    port: int = 9222,
) -> None:
    """Membuka Chrome ASLI (tanpa flag otomasi) agar pengguna login Google manual.

    Kenapa tidak memakai `launch_persistent_context` biasa: Playwright selalu
    menambahkan `--enable-automation` dan `navigator.webdriver=true`, sehingga
    Google menolak login dengan pesan
    "Browser atau aplikasi ini mungkin tidak aman".

    Solusi: jalankan chrome.exe sebagai proses normal dengan
    `--remote-debugging-port`, lalu SAMBUNGKAN Playwright lewat CDP
    (`connect_over_cdp`). Bagi Google, ini Chrome biasa yang dikendalikan
    DevTools — tidak terdeteksi sebagai browser otomasi.

    Password TIDAK pernah ditangani skrip ini; Anda mengetiknya sendiri.
    """
    import subprocess

    from playwright.sync_api import sync_playwright

    profile_path = Path(profile_dir) if profile_dir else DEFAULT_PROFILE_DIR
    chrome_exe = _find_chrome_exe()
    if not chrome_exe:
        print("[AUTH] chrome.exe tidak ditemukan. Pasang Google Chrome terlebih dahulu.")
        return

    if _profile_in_use(profile_path):
        print(
            f"[AUTH] Profil {profile_path} sedang dipakai proses Chrome lain.\n"
            "       Tutup jendela Chrome tersebut lalu jalankan ulang perintah ini."
        )
        return

    profile_path.mkdir(parents=True, exist_ok=True)
    print(f"[AUTH] Chrome   : {chrome_exe}")
    print(f"[AUTH] Profil   : {profile_path}")
    print(f"[AUTH] Debug port: {port}")
    print("[AUTH] Menjalankan Chrome tanpa flag otomasi ...")

    proc = subprocess.Popen(
        [
            chrome_exe,
            f"--remote-debugging-port={port}",
            f"--user-data-dir={profile_path}",
            "--no-first-run",
            "--no-default-browser-check",
            "--start-maximized",
            "https://accounts.google.com/ServiceLogin?service=mail",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    # Tunggu endpoint CDP siap (maks ~25 detik).
    cdp_ready = False
    for _ in range(25):
        try:
            import urllib.request

            with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=2) as r:
                if r.status == 200:
                    cdp_ready = True
                    break
        except Exception:
            pass
        time.sleep(1)

    if not cdp_ready:
        print("[AUTH] Endpoint debug Chrome tidak siap. Coba jalankan ulang.")
        return

    print("[AUTH] Chrome siap. Silakan login. Password diketik oleh Anda sendiri.")
    print(f"[AUTH] Skrip menunggu maksimal {timeout_sec // 60} menit.\n")

    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(f"http://127.0.0.1:{port}")
        context = browser.contexts[0] if browser.contexts else browser.new_context()
        page = context.pages[0] if context.pages else context.new_page()

        # Isi otomatis kolom email agar Anda hanya mengetik password.
        if email:
            try:
                page.wait_for_timeout(2000)
                box = page.locator('input[type="email"]')
                if box.count() > 0:
                    box.first.fill(email, timeout=8000)
                    print(f"[AUTH] Email terisi otomatis: {email}")
                    page.keyboard.press("Enter")
                    page.wait_for_timeout(2500)
            except Exception as exc:
                print(f"[AUTH] Isi email otomatis gagal ({exc}); isi manual saja.")

        session_cookie_names = {"SID", "SAPISID", "SSID", "HSID", "__Secure-1PSID"}
        deadline = time.time() + timeout_sec
        logged_in = False
        while time.time() < deadline:
            try:
                cookies = context.cookies()
                names = {
                    c.get("name")
                    for c in cookies
                    if "google" in (c.get("domain") or "")
                }
                if names & session_cookie_names:
                    logged_in = True
                    break
            except Exception:
                pass
            time.sleep(3)

        if logged_in:
            print("[AUTH] Sesi Google terdeteksi (cookie SID/SAPISID ada).")
            # Beri waktu Google menulis cookie ke disk sebelum Chrome ditutup.
            time.sleep(4)
        else:
            print("[AUTH] Batas waktu tercapai TANPA sesi Google terdeteksi.")
            print("[AUTH] Jendela Chrome dibiarkan terbuka; login lalu jalankan --check-login.")

        try:
            browser.close()
        except Exception:
            pass

    # Tutup Chrome hanya bila login berhasil agar profil tidak terkunci saat
    # crawl berikutnya; bila timeout, biarkan terbuka sesuai pesan di atas.
    if logged_in:
        try:
            proc.terminate()
            proc.wait(timeout=15)
        except Exception:
            try:
                subprocess.run(["taskkill", "/PID", str(proc.pid), "/F"], capture_output=True)
            except Exception:
                pass

    # Chrome modern menyimpan cookie di Default\Network\Cookies (bukan Default\Cookies).
    cookie_candidates = [
        profile_path / "Default" / "Network" / "Cookies",
        profile_path / "Default" / "Cookies",
    ]
    cookies_file = next((c for c in cookie_candidates if c.exists()), None)
    if cookies_file:
        size_kb = round(cookies_file.stat().st_size / 1024, 1)
        print(f"[AUTH] Cookie tersimpan: {cookies_file} ({size_kb} KB)")
    else:
        print("[AUTH] PERINGATAN: file cookie belum terbentuk di profil.")
    print("[AUTH] Selesai. Verifikasi dengan: --check-login")


def verify_login(profile_dir: Path | str | None = None, headless: bool = True) -> bool:
    """Memeriksa apakah profil benar-benar dalam keadaan login Google.

    Membuka google.com dengan profil yang sama lalu mencari penanda akun.
    Berguna untuk memastikan sesi tersimpan sebelum menjalankan crawl panjang.
    """
    from playwright.sync_api import sync_playwright

    profile_path = Path(profile_dir) if profile_dir else DEFAULT_PROFILE_DIR
    if not profile_path.exists():
        print(f"[CHECK] Profil belum ada: {profile_path}")
        return False
    if _profile_in_use(profile_path):
        print("[CHECK] Profil sedang dipakai Chrome lain; tutup dulu.")
        return False

    with sync_playwright() as p:
        try:
            context = p.chromium.launch_persistent_context(
                user_data_dir=str(profile_path),
                headless=headless,
                locale="id-ID",
                viewport={"width": 1366, "height": 900},
            )
        except Exception as exc:
            print(f"[CHECK] Gagal membuka profil: {exc}")
            return False

        page = context.pages[0] if context.pages else context.new_page()
        ok = False
        try:
            page.goto("https://www.google.com/maps", wait_until="domcontentloaded", timeout=45000)
            page.wait_for_timeout(4000)
            cookies = context.cookies()
            names = {c.get("name") for c in cookies if "google" in (c.get("domain") or "")}
            has_session = bool(names & {"SID", "SAPISID", "SSID", "HSID", "__Secure-1PSID"})
            avatar = page.locator('a[aria-label*="Akun Google"], a[aria-label*="Google Account"]').count() > 0
            ok = has_session or avatar
            print(f"[CHECK] cookie sesi Google : {has_session}")
            print(f"[CHECK] avatar akun terlihat: {avatar}")
        except Exception as exc:
            print(f"[CHECK] Error saat memeriksa: {exc}")
        finally:
            try:
                context.close()
            except Exception:
                pass

    print("[CHECK] HASIL:", "LOGIN AKTIF" if ok else "BELUM LOGIN")
    return ok


def run_crawl_modes(
    limit_per_hospital: int | None = None,
    mode: str = "headed",
    profile_dir: Path | str | None = None,
    expand_full_list: bool = True,
) -> dict[str, Any]:
    """Menjalankan crawl dalam satu atau beberapa mode dan menggabungkan ringkasannya.

    mode:
      - "headed"   : DEFAULT. Satu-satunya mode yang benar-benar memuat daftar
                     ulasan panjang (30–140+ kartu) dan menghormati sortir
                     "Terbaru". Jendela digeser ke luar layar.
      - "headless" : ~3x lebih cepat tetapi Google membatasi 8 kartu dan
                     mengabaikan sortir -> TIDAK memenuhi syarat "terbaru".
      - "both"     : headed lalu headless
    """
    if mode not in ("both", "headed", "headless"):
        raise ValueError(f"mode tidak dikenal: {mode}")

    passes: list[tuple[str, bool]] = []
    if mode in ("both", "headed"):
        passes.append(("headed", False))
    if mode in ("both", "headless"):
        passes.append(("headless", True))

    summaries: list[dict[str, Any]] = []
    for label, headless in passes:
        if len(passes) > 1:
            print(f"\n=== PASS {label.upper()} (headless={headless}) ===")
        summaries.append(
            run_crawl(
                limit_per_hospital=limit_per_hospital,
                headless=headless,
                profile_dir=profile_dir,
                expand_full_list=expand_full_list,
            )
        )

    if len(summaries) == 1:
        return summaries[0]

    return {
        "started_at": summaries[0]["started_at"],
        "finished_at": summaries[-1]["finished_at"],
        "passes": {label: s for (label, _), s in zip(passes, summaries)},
        "total_found": sum(s["total_found"] for s in summaries),
        "total_inserted": sum(s["total_inserted"] for s in summaries),
        "total_skipped": sum(s["total_skipped"] for s in summaries),
        "errors": [e for s in summaries for e in s["errors"]],
    }


def main() -> None:
    # Line-buffer stdout agar progres terlihat saat log di-redirect ke file
    # (tanpa ini, Python mem-buffer dan log tampak kosong selama crawl berjalan).
    try:
        sys.stdout.reconfigure(line_buffering=True, encoding="utf-8")
        sys.stderr.reconfigure(line_buffering=True, encoding="utf-8")
    except Exception:
        pass

    parser = argparse.ArgumentParser(
        description="Crawler Google Maps untuk 21 Rumah Sakit Surabaya Timur."
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Batas maksimal ulasan per rumah sakit (contoh: --limit 8).",
    )
    parser.add_argument(
        "--headed",
        action="store_true",
        help="Paksa browser terlihat (ini juga default; flag dipertahankan untuk kompatibilitas).",
    )
    parser.add_argument(
        "--headless",
        action="store_true",
        help=(
            "Jalankan mode headless. PERINGATAN: Google membatasi 8 kartu dan "
            "mengabaikan sortir Terbaru, sehingga tidak memenuhi syarat 'ulasan terbaru'."
        ),
    )
    parser.add_argument(
        "--mode",
        choices=("both", "headed", "headless"),
        default="headed",
        help=(
            "headed (DEFAULT): memuat daftar ulasan panjang + sortir Terbaru benar; "
            "headless: cepat tapi dibatasi 8 kartu; both: jalankan keduanya."
        ),
    )
    parser.add_argument(
        "--profile-dir",
        default=None,
        help=(
            "Folder profil Chrome permanen untuk menyimpan cookie login Google. "
            f"Default: {DEFAULT_PROFILE_DIR}"
        ),
    )
    parser.add_argument(
        "--no-expand",
        action="store_true",
        help="Jangan klik 'Lihat ulasan lainnya' (pakai hanya kartu yang sudah termuat).",
    )
    parser.add_argument(
        "--login",
        action="store_true",
        help=(
            "Buka browser headed ke halaman login Google lalu tunggu Anda menyelesaikan "
            "login. Cookie tersimpan di profil sehingga crawl otomatis berikutnya "
            "sudah dalam keadaan login."
        ),
    )
    parser.add_argument(
        "--email",
        default=None,
        help="Email Google yang diisi otomatis di halaman login (password tetap Anda ketik).",
    )
    parser.add_argument(
        "--check-login",
        action="store_true",
        help="Periksa apakah profil sudah login Google, lalu keluar.",
    )
    args = parser.parse_args()

    if args.check_login:
        verify_login(profile_dir=args.profile_dir, headless=not args.headed)
        return

    if args.login:
        login_google_maps(profile_dir=args.profile_dir, email=args.email)
        return

    if args.headless:
        mode = "headless"
    elif args.headed:
        mode = "headed"
    else:
        mode = args.mode

    result = run_crawl_modes(
        limit_per_hospital=args.limit,
        mode=mode,
        profile_dir=args.profile_dir,
        expand_full_list=not args.no_expand,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
