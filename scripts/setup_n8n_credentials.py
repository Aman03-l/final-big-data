"""Membuat 3 file credential n8n dengan ID tetap dari .env, dan opsional mengimpornya ke Docker.

Jalankan:
    python scripts/setup_n8n_credentials.py
    python scripts/setup_n8n_credentials.py --import-docker
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "src"))

from env_utils import load_env

IDS = {
    "postgres": "a1b2c3d4-0001-4000-8000-000000000001",
    "scraper": "a1b2c3d4-0002-4000-8000-000000000002",
    "router": "a1b2c3d4-0003-4000-8000-000000000003",
}


def build_credentials() -> list[dict[str, object]]:
    load_env(BASE / ".env")
    pw = os.environ.get("POSTGRES_PASSWORD", "")
    scraper = os.environ.get("SCRAPER_TOKEN", "")
    key = os.environ.get("ROUTER_API_KEY", "")

    missing = [
        n
        for n, v in (
            ("POSTGRES_PASSWORD", pw),
            ("SCRAPER_TOKEN", scraper),
            ("ROUTER_API_KEY", key),
        )
        if not v
    ]
    if missing:
        raise RuntimeError("Variabel berikut kosong di .env -> " + ", ".join(missing))

    return [
        {
            "id": IDS["postgres"],
            "name": "Postgres Analytics (postgres:5432)",
            "type": "postgres",
            "data": {
                "host": "postgres",
                "port": 5432,
                "database": "analytics",
                "user": "n8n",
                "password": pw,
                "ssl": "disable",
            },
        },
        {
            "id": IDS["scraper"],
            "name": "Scraper Service X-Token",
            "type": "httpHeaderAuth",
            "data": {"name": "X-Token", "value": scraper},
        },
        {
            "id": IDS["router"],
            "name": "9Router Bearer Auth",
            "type": "httpHeaderAuth",
            "data": {"name": "Authorization", "value": "Bearer " + key},
        },
    ]


def import_to_docker(cred_files: list[Path], container: str = "big-data") -> None:
    """Menyalin file JSON credential ke container n8n, mengimpor, lalu membersihkan file sementara."""
    remote_dir = "/tmp/n8n_creds_import"
    subprocess.run(["docker", "exec", container, "mkdir", "-p", remote_dir], check=True)
    try:
        for cf in cred_files:
            remote_path = f"{remote_dir}/{cf.name}"
            subprocess.run(
                ["docker", "cp", str(cf), f"{container}:{remote_path}"],
                check=True,
            )
            subprocess.run(
                ["docker", "exec", container, "n8n", "import:credentials", f"--input={remote_path}"],
                check=True,
            )
            print(f"  [IMPORT OK] {cf.name} -> container {container}")
    finally:
        subprocess.run(["docker", "exec", container, "rm", "-rf", remote_dir], check=False)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Buat 3 file JSON credential n8n dari .env (dan opsional impor langsung ke container Docker)."
    )
    parser.add_argument(
        "--import-docker",
        action="store_true",
        help="Langsung impor 3 credential ke container n8n `big-data`.",
    )
    parser.add_argument(
        "--container",
        default="big-data",
        help="Nama container n8n tujuan (default: big-data).",
    )
    args = parser.parse_args()

    try:
        creds = build_credentials()
    except RuntimeError as exc:
        print(f"GAGAL: {exc}")
        return 1

    out_dir = BASE / "workflows" / "credentials"
    out_dir.mkdir(parents=True, exist_ok=True)

    written: list[Path] = []
    for cred in creds:
        name = str(cred["name"])
        safe = (
            name.replace(" ", "_")
            .replace("(", "")
            .replace(")", "")
            .replace(":", "")
        )
        p = out_dir / (safe + ".json")
        p.write_text(json.dumps(cred, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        written.append(p)
        print("tulis", p)

    # Patch placeholder ID bila masih ada di workflow JSON
    wf_path = BASE / "workflows" / "rs_surabaya_sentiment_workflow.json"
    raw = wf_path.read_text(encoding="utf-8")
    patched = (
        raw.replace("REPLACE_POSTGRES_ANALYTICS_ID", IDS["postgres"])
        .replace("REPLACE_SCRAPER_HEADER_AUTH_ID", IDS["scraper"])
        .replace("REPLACE_9ROUTER_BEARER_AUTH_ID", IDS["router"])
    )
    if patched != raw:
        wf_path.write_text(patched, encoding="utf-8")

    data = json.loads(patched)
    print("\nworkflow:", data.get("name"))
    for n in data["nodes"]:
        print(" -", n["name"], "->", json.dumps(n.get("credentials", {}), ensure_ascii=False))

    if args.import_docker:
        print(f"\nMengimpor credential ke container '{args.container}'...")
        import_to_docker(written, container=args.container)
        print("Selesai. Buka http://localhost:5678 -> Credentials untuk memastikan 3 credential aktif.")
    else:
        print(
            "\nFile credential siap di workflows/credentials/ (diblokir .gitignore).\n"
            "Untuk langsung mengimpor ke container n8n, jalankan:\n"
            "  python scripts/setup_n8n_credentials.py --import-docker"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
