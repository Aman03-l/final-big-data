"""Verifikasi end-to-end konsistensi data (PostgreSQL atau mode offline CSV)."""

from __future__ import annotations

import argparse
import csv
import json
import sys
import zipfile
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR / "src"))

from env_utils import get_db_config

EXPORT_DIR = BASE_DIR / "data_export"
DETAIL_CSV = EXPORT_DIR / "dataset_hospital_sentiment_detail.csv"
SUMMARY_CSV = EXPORT_DIR / "dataset_hospital_summary.csv"
DASHBOARD_JSON = EXPORT_DIR / "dataset_dashboard.json"
POWERBI_XLSX = EXPORT_DIR / "dataset_powerbi_ready.xlsx"


def verify_db() -> int:
    import psycopg2

    conn = psycopg2.connect(**get_db_config())
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM analytics.dim_hospital")
            n_hosp = cur.fetchone()[0]
            cur.execute("SELECT COUNT(*) FROM analytics.raw_posts")
            n_raw = cur.fetchone()[0]
            cur.execute("SELECT COUNT(*) FROM analytics.fact_sentiment")
            n_fact = cur.fetchone()[0]
            cur.execute("SELECT COUNT(*) FROM analytics.raw_posts WHERE is_analyzed = FALSE")
            n_unanalyzed = cur.fetchone()[0]
            cur.execute("SELECT COUNT(*) FROM analytics.fact_sentiment WHERE model_version = 'parse_failed'")
            n_pf = cur.fetchone()[0]
            cur.execute(
                """
                SELECT COUNT(*) FROM analytics.fact_sentiment
                WHERE (sentiment_label = 'positif' AND sentiment_score < 0)
                   OR (sentiment_label = 'negatif' AND sentiment_score > 0)
                """
            )
            n_mismatch = cur.fetchone()[0]

            cur.execute(
                """
                SELECT sentiment_label, COUNT(*)
                FROM analytics.fact_sentiment
                GROUP BY 1 ORDER BY 1
                """
            )
            sent_dist = dict(cur.fetchall())

            cur.execute(
                """
                SELECT aspect, COUNT(*), ROUND(AVG(sentiment_score)::NUMERIC, 3)
                FROM analytics.fact_sentiment
                GROUP BY 1 ORDER BY 2 DESC
                """
            )
            asp_dist = cur.fetchall()

            cur.execute(
                """
                SELECT nama_rumah_sakit FROM analytics.v_hospital_summary
                WHERE total_ulasan = 0 ORDER BY nama_rumah_sakit
                """
            )
            zero_rs = [r[0] for r in cur.fetchall()]

            cur.execute(
                """
                SELECT s.nama_rumah_sakit, s.total_ulasan, COUNT(r.id) AS raw_count
                FROM analytics.v_hospital_summary s
                LEFT JOIN analytics.raw_posts r ON r.hospital_name = s.nama_rumah_sakit
                GROUP BY s.nama_rumah_sakit, s.total_ulasan
                HAVING s.total_ulasan <> COUNT(r.id)
                """
            )
            diffs = cur.fetchall()
    finally:
        conn.close()

    pos = sent_dist.get("positif", 0)
    net = sent_dist.get("netral", 0)
    neg = sent_dist.get("negatif", 0)
    nss = ((pos - neg) / n_fact) if n_fact else None
    lainnya_cnt = sum(c for a, c, _ in asp_dist if a == "lainnya")
    lainnya_pct = (100.0 * lainnya_cnt / n_fact) if n_fact else 0.0

    print("=== VERIFIKASI END-TO-END (POSTGRESQL) ===")
    print(f"dim_hospital          : {n_hosp} (target: 21)")
    print(f"raw_posts             : {n_raw}")
    print(f"fact_sentiment        : {n_fact} (cocok raw_posts: {n_fact == n_raw})")
    print(f"is_analyzed = false   : {n_unanalyzed}")
    print(f"model parse_failed    : {n_pf}")
    print(f"label_score_mismatch  : {n_mismatch}")
    print(f"Distribusi sentimen   : positif={pos}, netral={net}, negatif={neg}")
    print(f"NSS total (manual)    : {f'{nss:+.4f}' if nss is not None else 'N/A'}")
    print(f"Porsi aspek 'lainnya' : {lainnya_cnt}/{n_fact} ({lainnya_pct:.1f}%)")
    if lainnya_pct > 25:
        print("  [PERINGATAN] Porsi 'lainnya' > 25%, tinjau ulang kategori aspek!")
    print("\nDistribusi Aspek:")
    for asp, cnt, avg_s in asp_dist:
        print(f"  - {asp:22s}: {cnt:4d} (rata skor {avg_s})")
    print(f"\nRS dengan 0 ulasan ({len(zero_rs)}): {', '.join(zero_rs) if zero_rs else '-'}")
    print(f"Selisih v_hospital_summary vs raw_posts: {len(diffs)}")
    for d in diffs:
        print(f"  [SELISIH] {d}")

    checks_ok = (
        n_hosp == 21
        and n_raw > 0
        and n_fact == n_raw
        and n_unanalyzed == 0
        and n_pf == 0
        and n_mismatch == 0
        and len(zero_rs) == 0
        and len(diffs) == 0
        and lainnya_pct <= 25.0
    )
    print(f"\nSTATUS VERIFIKASI: {'PASS' if checks_ok else 'FAIL'}")
    if n_raw == 0:
        print("Petunjuk: isi PostgreSQL dari data_export/ lewat `python scripts/seed_from_export.py`.")
    return 0 if checks_ok else 1


def verify_offline_export() -> int:
    """Verifikasi konsistensi silang seluruh berkas di data_export/ tanpa PostgreSQL."""
    for p in (DETAIL_CSV, SUMMARY_CSV, DASHBOARD_JSON, POWERBI_XLSX):
        if not p.is_file():
            print(f"[FAIL] File ekspor tidak ditemukan: {p}")
            return 1

    with DETAIL_CSV.open("r", encoding="utf-8-sig", newline="") as f:
        detail = list(csv.DictReader(f))
    with SUMMARY_CSV.open("r", encoding="utf-8-sig", newline="") as f:
        summary = list(csv.DictReader(f))
    dash = json.loads(DASHBOARD_JSON.read_text(encoding="utf-8"))

    labels = Counter(r["label_sentimen"] for r in detail)
    aspects: dict[str, list[float]] = defaultdict(list)
    by_rs: dict[str, list[dict[str, str]]] = defaultdict(list)
    mismatches = 0
    ratings: list[int] = []
    dates: list[str] = []

    for r in detail:
        lbl = r["label_sentimen"]
        sc = float(r["skor_sentimen"])
        aspects[r["kategori_aspek"]].append(sc)
        by_rs[r["nama_rumah_sakit"]].append(r)
        if r.get("rating_bintang"):
            ratings.append(int(r["rating_bintang"]))
        if r.get("tanggal_ulasan"):
            dates.append(r["tanggal_ulasan"])
        if (lbl == "positif" and sc < 0) or (lbl == "negatif" and sc > 0):
            mismatches += 1

    summary_diffs = 0
    for s in summary:
        rs = s["nama_rumah_sakit"]
        rows = by_rs[rs]
        if int(s["total_ulasan"]) != len(rows):
            summary_diffs += 1

    # Hitung jumlah baris di XLSX tanpa ketergantungan openpyxl
    xlsx_counts: dict[str, int] = {}
    with zipfile.ZipFile(POWERBI_XLSX, "r") as z:
        ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
        wb_xml = ET.fromstring(z.read("xl/workbook.xml"))
        sheet_names = [el.attrib["name"] for el in wb_xml.findall(".//m:sheet", ns)]
        for idx, sname in enumerate(sheet_names, start=1):
            s_xml = ET.fromstring(z.read(f"xl/worksheets/sheet{idx}.xml"))
            xlsx_counts[sname] = max(0, len(s_xml.findall(".//m:sheetData/m:row", ns)) - 1)

    n_total = len(detail)
    pos, net, neg = labels["positif"], labels["netral"], labels["negatif"]
    nss = (pos - neg) / n_total if n_total else 0.0
    avg_rating = sum(ratings) / len(ratings) if ratings else 0.0
    lainnya_cnt = len(aspects.get("lainnya", []))
    lainnya_pct = 100.0 * lainnya_cnt / n_total if n_total else 0.0

    json_match = len(dash.get("detail", [])) == n_total and len(dash.get("summary", [])) == len(summary)
    xlsx_match = (
        xlsx_counts.get("Ringkasan_RS") == len(summary)
        and xlsx_counts.get("Detail_Ulasan_Pasien") == n_total
    )

    print("=== VERIFIKASI END-TO-END (OFFLINE data_export/) ===")
    print(f"Rumah sakit (summary) : {len(summary)} (target: 21)")
    print(f"Total ulasan (detail) : {n_total}")
    print(f"Rentang tanggal       : {min(dates) if dates else '-'} -> {max(dates) if dates else '-'}")
    print(f"Distribusi sentimen   : positif={pos}, netral={net}, negatif={neg}")
    print(f"NSS total             : {nss:+.4f}")
    print(f"Rata-rata bintang     : {avg_rating:.4f}")
    print(f"label_score_mismatch  : {mismatches}")
    print(f"Porsi aspek 'lainnya' : {lainnya_cnt}/{n_total} ({lainnya_pct:.1f}%)")
    print(f"Selisih summary/detail: {summary_diffs}")
    print(f"Cocok JSON dashboard  : {json_match}")
    print(f"Cocok XLSX Power BI   : {xlsx_match} ({xlsx_counts})")
    print("\nDistribusi Aspek:")
    for asp, vals in sorted(aspects.items(), key=lambda kv: -len(kv[1])):
        avg_s = sum(vals) / len(vals)
        print(f"  - {asp:22s}: {len(vals):4d} (rata skor {avg_s:+.3f})")

    checks_ok = (
        len(summary) == 21
        and n_total > 0
        and mismatches == 0
        and summary_diffs == 0
        and json_match
        and xlsx_match
        and lainnya_pct <= 25.0
    )
    print(f"\nSTATUS VERIFIKASI: {'PASS' if checks_ok else 'FAIL'}")
    return 0 if checks_ok else 1


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Verifikasi konsistensi data end-to-end (PostgreSQL atau offline CSV/JSON/XLSX)."
    )
    parser.add_argument(
        "--from-csv",
        action="store_true",
        help="Verifikasi berkas di data_export/ secara offline tanpa koneksi PostgreSQL.",
    )
    args = parser.parse_args()
    return verify_offline_export() if args.from_csv else verify_db()


if __name__ == "__main__":
    sys.exit(main())
