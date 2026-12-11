"""Menyelaraskan path Excel di model Power BI dengan lokasi repo saat ini.

Mengapa perlu: query M di Power BI (`File.Contents`) hanya menerima **path
absolut**, bukan path relatif. Jadi kalau repo di-clone/dipindah ke folder lain,
model akan gagal refresh karena masih menunjuk folder lama.

Skrip ini menulis ulang path di semua file `.tmdl` pada folder
`dashboard/Dashboard_RS_Surabaya.SemanticModel/definition/tables/` agar menunjuk ke
`data_export/dataset_powerbi_ready.xlsx` di dalam repo ini.

Jalankan sekali setelah clone:
    python scripts/fix_powerbi_path.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
TABLES_DIR = BASE_DIR / "dashboard" / "Dashboard_RS_Surabaya.SemanticModel" / "definition" / "tables"
XLSX = (BASE_DIR / "data_export" / "dataset_powerbi_ready.xlsx").as_posix()

PATTERN = re.compile(r'File\.Contents\("[^"]*dataset_powerbi_ready\.xlsx"\)')


def main() -> int:
    if not TABLES_DIR.is_dir():
        print(f"GAGAL: folder tidak ditemukan -> {TABLES_DIR}")
        return 1
    if not (BASE_DIR / "data_export" / "dataset_powerbi_ready.xlsx").is_file():
        print("PERINGATAN: dataset_powerbi_ready.xlsx belum ada.")
        print("Jalankan dulu: python src/export_dataset.py; python src/generate_excel.py")
        print("(path tetap akan diperbaiki, tapi model belum bisa refresh.)")

    target = f'File.Contents("{XLSX}")'
    changed = 0
    for tmdl in sorted(TABLES_DIR.glob("*.tmdl")):
        text = tmdl.read_text(encoding="utf-8")
        new_text, n = PATTERN.subn(target, text)
        if n:
            if new_text != text:
                tmdl.write_text(new_text, encoding="utf-8")
                changed += 1
            print(f"  {tmdl.name}: {n} path diperbarui")

    print(f"\nSelesai. {changed} file diubah.")
    print(f"Path Excel sekarang: {XLSX}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
