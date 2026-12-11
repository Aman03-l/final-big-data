"""Loader sederhana file .env menggunakan stdlib Python saja (tanpa python-dotenv)."""

from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def load_env(env_path: Path | None = None) -> dict[str, str]:
    """Membaca pasangan KEY=VALUE dari .env ke os.environ tanpa menimpa env yang sudah ada."""
    target = env_path or (BASE_DIR / ".env")
    loaded: dict[str, str] = {}
    if not target.exists():
        return loaded

    for raw_line in target.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if (value.startswith('"') and value.endswith('"')) or (
            value.startswith("'") and value.endswith("'")
        ):
            value = value[1:-1]
        loaded[key] = value
        os.environ.setdefault(key, value)
    return loaded


def get_db_config() -> dict[str, object]:
    """Mengembalikan parameter koneksi PostgreSQL dari host (localhost:5433, db analytics).

    Password TIDAK punya nilai default: wajib diisi lewat `POSTGRES_PASSWORD` di `.env`.
    """
    load_env()
    password = os.environ.get("POSTGRES_PASSWORD")
    if not password:
        raise RuntimeError(
            "POSTGRES_PASSWORD belum diset. Salin .env.example menjadi .env lalu isi nilainya."
        )
    return {
        "host": os.environ.get("PG_HOST", "127.0.0.1"),
        "port": int(os.environ.get("PG_PORT", "5433")),
        "dbname": os.environ.get("PG_DATABASE", "analytics"),
        "user": os.environ.get("PG_USER", "n8n"),
        "password": password,
    }
