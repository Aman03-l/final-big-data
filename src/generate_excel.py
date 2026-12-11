"""Membuat file Excel siap Power BI (data_export/dataset_powerbi_ready.xlsx) dengan 2 sheet."""

from __future__ import annotations

import argparse
import datetime as dt
import decimal
import sys
from pathlib import Path
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

_SRC_DIR = Path(__file__).resolve().parent
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from env_utils import get_db_config

BASE_DIR = _SRC_DIR.parent
EXPORT_DIR = BASE_DIR / "data_export"
XLSX_PATH = EXPORT_DIR / "dataset_powerbi_ready.xlsx"


def _excel_value(val: Any) -> Any:
    if isinstance(val, decimal.Decimal):
        return float(val)
    if isinstance(val, dt.datetime) and val.tzinfo is not None:
        raise ValueError(
            "Kolom datetime masih memiliki timezone! Pastikan view memakai AT TIME ZONE 'Asia/Jakarta'."
        )
    return val


def _write_sheet(ws: Any, headers: list[str], rows: list[tuple[Any, ...]]) -> None:
    header_fill = PatternFill(start_color="0F1B2D", end_color="0F1B2D", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True)
    header_align = Alignment(horizontal="center", vertical="center")

    ws.append(headers)
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = header_align

    for row in rows:
        ws.append([_excel_value(v) for v in row])

    # Auto-fit lebar kolom maksimal 50
    for col_idx, header in enumerate(headers, start=1):
        max_len = len(str(header))
        for r_idx in range(2, len(rows) + 2):
            v = ws.cell(row=r_idx, column=col_idx).value
            if v is not None:
                max_len = max(max_len, len(str(v)))
        ws.column_dimensions[get_column_letter(col_idx)].width = min(max_len + 3, 50)


def generate_excel(force: bool = False) -> Path:
    import psycopg2

    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    conn = psycopg2.connect(**get_db_config())
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT nama_rumah_sakit, tipe_rs, kelas_rs, kecamatan, total_ulasan,
                       rata_rata_bintang, rata_skor_sentimen, ulasan_positif,
                       ulasan_netral, ulasan_negatif, persentase_positif, persentase_negatif
                FROM analytics.v_hospital_summary
                ORDER BY rata_skor_sentimen DESC NULLS LAST, nama_rumah_sakit ASC
                """
            )
            summary_headers = [d[0] for d in cur.description]
            summary_rows = cur.fetchall()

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
            detail_headers = [d[0] for d in cur.description]
            detail_rows = cur.fetchall()
    finally:
        conn.close()

    if not detail_rows and not force and XLSX_PATH.exists() and XLSX_PATH.stat().st_size > 10_000:
        raise RuntimeError(
            "Database tidak memiliki data analisis (0 baris di v_hospital_sentiment_detail). "
            "Pembuatan Excel dibatalkan agar tidak menimpa data_export/dataset_powerbi_ready.xlsx. "
            "Muat data dulu dengan `python scripts/seed_from_export.py` atau jalankan dengan `--force`."
        )

    wb = Workbook()
    ws_summary = wb.active
    ws_summary.title = "Ringkasan_RS"
    _write_sheet(ws_summary, summary_headers, summary_rows)

    ws_detail = wb.create_sheet(title="Detail_Ulasan_Pasien")
    _write_sheet(ws_detail, detail_headers, detail_rows)

    wb.save(XLSX_PATH)
    verify_excel(XLSX_PATH)
    return XLSX_PATH


def verify_excel(path: Path) -> None:
    wb = load_workbook(path, read_only=True)
    print(f"Verifikasi Excel: {path}")
    print(f"Nama sheet: {wb.sheetnames}")
    for name in wb.sheetnames:
        ws = wb[name]
        rows = list(ws.iter_rows(values_only=True))
        n_rows = max(0, len(rows) - 1)
        n_cols = len(rows[0]) if rows else 0
        print(f"  - {name}: {n_rows} baris data, {n_cols} kolom")
        for sample_idx, sample_row in enumerate(rows[:3]):
            print(f"    baris {sample_idx}: {sample_row}")
    wb.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Buat Excel siap Power BI dari PostgreSQL.")
    parser.add_argument(
        "--force",
        action="store_true",
        help="Tetap timpa Excel walau tabel di PostgreSQL kosong (0 baris).",
    )
    args = parser.parse_args()
    generate_excel(force=args.force)
