"""Memuat ulang dataset teranalisis dari data_export/ ke PostgreSQL secara idempoten.

Berguna setelah `git clone` dan `docker compose up -d` bila ingin langsung
mengisi tabel `analytics.raw_posts` dan `analytics.fact_sentiment` dengan
428 ulasan teranalisis tanpa harus crawl ulang dari Google Maps.

Idempoten: memakai `source_id` SHA-256 deterministik dan `ON CONFLICT DO NOTHING`,
sehingga aman dijalankan berulang kali tanpa menggandakan data.
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR / "src"))

from env_utils import get_db_config, load_env
from scrape_all_real_maps import make_source_id

DEFAULT_CSV = BASE_DIR / "data_export" / "dataset_hospital_sentiment_detail.csv"
WIB = timezone(timedelta(hours=7))


def seed_from_csv(csv_path: Path = DEFAULT_CSV, model_version: str | None = None) -> dict[str, int]:
    import psycopg2

    load_env(BASE_DIR / ".env")
    resolved_model = model_version or os.environ.get("MODEL_ID", "cbai/deepseek-v4.1-flash")

    if not csv_path.is_file():
        raise FileNotFoundError(f"File dataset tidak ditemukan: {csv_path}")

    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))

    if not rows:
        raise ValueError(f"Dataset CSV kosong: {csv_path}")

    conn = psycopg2.connect(**get_db_config())
    conn.autocommit = False
    stats = {"total_csv": len(rows), "raw_inserted": 0, "fact_inserted": 0, "skipped_unknown_rs": 0}
    crawl_run_id = str(uuid.uuid4())

    try:
        with conn.cursor() as cur:
            cur.execute("SELECT name, hospital_id FROM analytics.dim_hospital")
            hosp_map = dict(cur.fetchall())

            for row in rows:
                h_name = (row.get("nama_rumah_sakit") or "").strip()
                hospital_id = hosp_map.get(h_name)
                if hospital_id is None:
                    stats["skipped_unknown_rs"] += 1
                    print(f"  [WARN] RS tidak ditemukan di dim_hospital: {h_name}")
                    continue

                author = (row.get("pengulas") or "").strip()
                text_raw = (row.get("ulasan_asli") or "").strip()
                rating_str = (row.get("rating_bintang") or "").strip()
                rating = int(rating_str) if rating_str else None
                review_date = (row.get("tanggal_ulasan") or "").strip() or None
                source_id = make_source_id(h_name, author, text_raw)

                cur.execute(
                    """
                    INSERT INTO analytics.raw_posts
                        (source, source_id, hospital_name, author, rating, review_date,
                         text_raw, is_analyzed, crawl_run_id)
                    VALUES
                        ('google_maps', %s, %s, %s, %s, %s, %s, TRUE, %s)
                    ON CONFLICT (source, source_id) DO NOTHING
                    RETURNING id
                    """,
                    (
                        source_id,
                        h_name,
                        author or None,
                        rating,
                        review_date,
                        text_raw,
                        crawl_run_id,
                    ),
                )
                inserted = cur.fetchone()
                if inserted:
                    post_id = inserted[0]
                    stats["raw_inserted"] += 1
                else:
                    cur.execute(
                        "SELECT id FROM analytics.raw_posts WHERE source = 'google_maps' AND source_id = %s",
                        (source_id,),
                    )
                    post_id = cur.fetchone()[0]
                    cur.execute(
                        "UPDATE analytics.raw_posts SET is_analyzed = TRUE WHERE id = %s AND is_analyzed = FALSE",
                        (post_id,),
                    )

                analyzed_str = (row.get("dianalisis_pada") or "").strip()
                analyzed_at = None
                if analyzed_str:
                    dt_parsed = datetime.fromisoformat(analyzed_str)
                    analyzed_at = dt_parsed if dt_parsed.tzinfo else dt_parsed.replace(tzinfo=WIB)

                cur.execute(
                    """
                    INSERT INTO analytics.fact_sentiment
                        (post_id, hospital_id, sentiment_label, sentiment_score,
                         aspect, summary, analyzed_at, model_version)
                    VALUES (%s, %s, %s, %s, %s, %s, COALESCE(%s, NOW()), %s)
                    ON CONFLICT (post_id) DO NOTHING
                    """,
                    (
                        post_id,
                        hospital_id,
                        (row.get("label_sentimen") or "netral").strip().lower(),
                        float(row.get("skor_sentimen") or 0.0),
                        (row.get("kategori_aspek") or "lainnya").strip(),
                        (row.get("ringkasan_ai") or "Ulasan pasien").strip()[:500],
                        analyzed_at,
                        resolved_model,
                    ),
                )
                if cur.rowcount == 1:
                    stats["fact_inserted"] += 1

        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    print(
        f"Seed selesai dari {csv_path.name}: total_csv={stats['total_csv']}, "
        f"raw_inserted={stats['raw_inserted']}, fact_inserted={stats['fact_inserted']}, "
        f"skipped_unknown_rs={stats['skipped_unknown_rs']}"
    )
    return stats


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Isi PostgreSQL dari data_export/dataset_hospital_sentiment_detail.csv (idempoten)."
    )
    parser.add_argument(
        "--csv",
        type=Path,
        default=DEFAULT_CSV,
        help=f"Path file CSV detail ulasan (default: {DEFAULT_CSV})",
    )
    parser.add_argument(
        "--model-version",
        default=None,
        help="Nilai kolom model_version di fact_sentiment (default: MODEL_ID dari .env).",
    )
    args = parser.parse_args()
    seed_from_csv(csv_path=args.csv, model_version=args.model_version)
    return 0


if __name__ == "__main__":
    sys.exit(main())
