"""Verifikasi: apakah ulasan tersimpan per RS memang 10 TERBARU dari Google Maps?

Membandingkan 10 tanggal teratas di DB dengan 10 tanggal teratas yang tampil di
Google Maps (headed + sortir Terbaru). Ini pembuktian nyata syarat
"ulasan dasar diambil dari yang terbaru".
"""

from __future__ import annotations

import sys
import urllib.parse
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR / "src"))

from env_utils import get_db_config
import scrape_all_real_maps as S

# Uji 3 RS yang berbeda karakter (banyak ulasan, sedang, sedikit)
TEST_NAMES = ["RSUD Dr. Soetomo", "RS Jiwa Menur", "RSIA Ferina"]


def main() -> int:
    import psycopg2
    from playwright.sync_api import sync_playwright

    profile = S.DEFAULT_PROFILE_DIR
    if not profile.exists():
        print(
            f"PERINGATAN: profil login belum ada di {profile}. "
            "Jalankan dulu `python src/scrape_all_real_maps.py --login`."
        )
        return 1
    if S._profile_in_use(profile):
        print(f"GAGAL: profil {profile} sedang dipakai Chrome lain. Tutup dulu.")
        return 1

    conn = psycopg2.connect(**get_db_config())
    cur = conn.cursor()

    print("=" * 78)
    print("VERIFIKASI: ulasan tersimpan vs 10 terbaru di Google Maps")
    print("=" * 78)

    try:
        with sync_playwright() as p:
            ctx = p.chromium.launch_persistent_context(
                user_data_dir=str(profile),
                headless=False,
                args=["--window-position=-2400,-2400", "--window-size=1400,950"],
                locale="id-ID",
                viewport={"width": 1366, "height": 900},
            )
            page = ctx.pages[0] if ctx.pages else ctx.new_page()

            for name in TEST_NAMES:
                hosp = next((h for h in S.HOSPITALS if h["name"] == name), None)
                if not hosp:
                    print(f"\n[SKIP] {name} tidak ada di daftar")
                    continue

                print(f"\n{'-' * 78}")
                print(f"RS: {name}")
                print(f"{'-' * 78}")

                # --- dari DB ---
                cur.execute(
                    """
                    SELECT review_date, author, LEFT(text_raw, 40)
                    FROM analytics.raw_posts
                    WHERE hospital_name = %s AND source = 'google_maps'
                    ORDER BY review_date DESC NULLS LAST
                    LIMIT 10
                    """,
                    (name,),
                )
                db_rows = cur.fetchall()
                print(f"\nDB ({len(db_rows)} teratas):")
                for d, a, t in db_rows:
                    print(
                        f"   {d} | {(a or '-')[:20]:20} | "
                        f"{(t or '').replace(chr(10), ' ')[:35]}"
                    )

                # --- dari Google Maps ---
                page.goto(
                    "https://www.google.com/maps/search/" + urllib.parse.quote_plus(hosp["query"]),
                    wait_until="domcontentloaded",
                    timeout=45000,
                )
                page.wait_for_timeout(4000)

                if S._is_login_wall(page):
                    S._dismiss_login_wall(page)

                cards_link = page.locator("a.hfpxzc")
                if page.locator("h1").count() == 0 and cards_link.count() > 0:
                    for c_idx in range(cards_link.count()):
                        label = cards_link.nth(c_idx).get_attribute("aria-label") or ""
                        if S.verify_place_title(
                            label, hosp["must_contain"], hosp["must_not_contain"]
                        ):
                            cards_link.nth(c_idx).click(timeout=8000)
                            page.wait_for_timeout(3000)
                            break

                S._open_reviews_panel(page)
                ok = S._sort_by_newest(page)
                S._load_cards(page, 12)
                live = S._extract_card_reviews(page, name, None)
                live = [r for r in live if len(r["text_raw"]) > 8][:10]

                print(f"\nGoogle Maps LIVE ({len(live)} teratas, sortir={'OK' if ok else 'GAGAL'}):")
                for r in live:
                    print(
                        f"   {r['review_date']} | {r['author'][:20]:20} | "
                        f"{r['text_raw'].replace(chr(10), ' ')[:35]}"
                    )

                # --- bandingkan ---
                db_dates = [r[0] for r in db_rows if r[0]]
                live_dates = [r["review_date"] for r in live if r["review_date"]]
                overlap = len(set(db_dates) & set(live_dates))
                print(
                    f"\n   overlap tanggal: {overlap}/{min(len(db_dates), len(live_dates))} "
                    f"| DB terbaru={max(db_dates) if db_dates else '-'} "
                    f"| LIVE terbaru={max(live_dates) if live_dates else '-'}"
                )

            ctx.close()
    finally:
        conn.close()

    print("\n" + "=" * 78)
    return 0


if __name__ == "__main__":
    sys.exit(main())
