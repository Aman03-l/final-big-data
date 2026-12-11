"""Export dataset dari PostgreSQL ke CSV (utf-8-sig) dan JSON untuk dashboard."""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import decimal
import json
import sys
from pathlib import Path
from typing import Any

_SRC_DIR = Path(__file__).resolve().parent
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from env_utils import get_db_config

BASE_DIR = _SRC_DIR.parent
EXPORT_DIR = BASE_DIR / "data_export"


def _serialize(val: Any) -> Any:
    if isinstance(val, (dt.datetime, dt.date)):
        return val.isoformat()
    if isinstance(val, decimal.Decimal):
        return float(val)
    return val


def export_all(force: bool = False) -> dict[str, int]:
    import psycopg2

    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    conn = psycopg2.connect(**get_db_config())
    counts: dict[str, int] = {}

    try:
        with conn.cursor() as cur:
            # 1. Detail ulasan (urut fact_id)
            cur.execute(
                """
                SELECT fact_id, nama_rumah_sakit, tipe_rs, kelas_rs, kecamatan,
                       rating_bintang, tanggal_ulasan, pengulas, ulasan_asli,
                       label_sentimen, skor_sentimen, kategori_aspek, ringkasan_ai,
                       dianalisis_pada
                FROM analytics.v_hospital_sentiment_detail
                ORDER BY fact_id ASC
                """
            )
            detail_cols = [desc[0] for desc in cur.description]
            detail_rows = cur.fetchall()

            detail_csv = EXPORT_DIR / "dataset_hospital_sentiment_detail.csv"
            if not detail_rows and not force and detail_csv.exists() and detail_csv.stat().st_size > 200:
                raise RuntimeError(
                    "Database tidak memiliki data analisis (0 baris di v_hospital_sentiment_detail). "
                    "Ekspor dibatalkan agar tidak menimpa dataset yang sudah ada di data_export/. "
                    "Muat data dulu dengan `python scripts/seed_from_export.py` atau jalankan dengan `--force`."
                )

            with detail_csv.open("w", encoding="utf-8-sig", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(detail_cols)
                for row in detail_rows:
                    writer.writerow([_serialize(v) for v in row])
            counts["detail_rows"] = len(detail_rows)

            # 2. Ringkasan per RS (urut rata_skor_sentimen DESC NULLS LAST)
            cur.execute(
                """
                SELECT nama_rumah_sakit, tipe_rs, kelas_rs, kecamatan, total_ulasan,
                       rata_rata_bintang, rata_skor_sentimen, ulasan_positif,
                       ulasan_netral, ulasan_negatif, persentase_positif, persentase_negatif
                FROM analytics.v_hospital_summary
                ORDER BY rata_skor_sentimen DESC NULLS LAST, nama_rumah_sakit ASC
                """
            )
            summary_cols = [desc[0] for desc in cur.description]
            summary_rows = cur.fetchall()

            summary_csv = EXPORT_DIR / "dataset_hospital_summary.csv"
            with summary_csv.open("w", encoding="utf-8-sig", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(summary_cols)
                for row in summary_rows:
                    writer.writerow([_serialize(v) for v in row])
            counts["summary_rows"] = len(summary_rows)

            # 3. JSON detail + summary untuk dashboard HTML offline
            detail_json_rows = [
                {col: _serialize(val) for col, val in zip(detail_cols, row)}
                for row in detail_rows
            ]
            summary_json_rows = [
                {col: _serialize(val) for col, val in zip(summary_cols, row)}
                for row in summary_rows
            ]
            json_path = EXPORT_DIR / "dataset_dashboard.json"
            json_path.write_text(
                json.dumps(
                    {"summary": summary_json_rows, "detail": detail_json_rows},
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            counts["json_detail_rows"] = len(detail_json_rows)
    finally:
        conn.close()

    print(
        f"Export selesai ke {EXPORT_DIR}: detail={counts['detail_rows']} baris, "
        f"summary={counts['summary_rows']} baris."
    )
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Export dataset dari PostgreSQL ke CSV dan JSON.")
    parser.add_argument(
        "--force",
        action="store_true",
        help="Tetap timpa file ekspor walau tabel di PostgreSQL kosong (0 baris).",
    )
    args = parser.parse_args()
    export_all(force=args.force)
