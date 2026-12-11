"""Perbarui workflow n8n di container agar memakai mode 'headed'.

Login n8n punya rate limit agresif, jadi semua panggilan API dilakukan dalam
SATU sesi (cookie disimpan) dan dipecah seminimal mungkin.

Catatan API n8n 2.48.5:
- Respons selalu dibungkus `{"data": {...}}`.
- Update workflow memakai PATCH (bukan PUT).
- Aktivasi memakai POST /rest/workflows/:id/activate dengan body {versionId}.

Jalankan:
    python scripts/update_n8n_workflow_mode.py
    python scripts/update_n8n_workflow_mode.py --workflow-id <ID_WORKFLOW>
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from http.cookiejar import CookieJar
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR / "src"))

from env_utils import load_env

BASE_URL = "http://127.0.0.1:5678"
WORKFLOW_FILE = BASE_DIR / "workflows" / "rs_surabaya_sentiment_workflow.json"


def load_credentials() -> tuple[str, str]:
    load_env(BASE_DIR / ".env")
    email = os.environ.get("N8N_BASIC_AUTH_USER") or os.environ.get("N8N_USER") or ""
    password = os.environ.get("N8N_BASIC_AUTH_PASSWORD") or os.environ.get("N8N_PASSWORD") or ""
    return email, password


def unwrap(body: Any) -> Any:
    """n8n membungkus semua respons REST di dalam key `data`."""
    if isinstance(body, dict) and "data" in body:
        return body["data"]
    return body


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Sinkronkan workflow n8n di container agar memakai mode 'headed'."
    )
    parser.add_argument(
        "--workflow-id",
        default=None,
        help="ID workflow n8n (opsional; otomatis dicari berdasarkan nama workflow bila kosong).",
    )
    parser.add_argument(
        "--base-url",
        default=BASE_URL,
        help=f"URL instance n8n (default: {BASE_URL}).",
    )
    args = parser.parse_args()

    email, password = load_credentials()
    if not email or not password:
        print("GAGAL: N8N_BASIC_AUTH_USER / N8N_BASIC_AUTH_PASSWORD kosong di .env")
        return 1
    print(f"n8n login sebagai: {email}")

    jar = CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))

    def call(method: str, path: str, payload: dict[str, Any] | None = None) -> tuple[int, Any]:
        url = args.base_url.rstrip("/") + path
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        req = urllib.request.Request(url, data=data, method=method)
        if data:
            req.add_header("Content-Type", "application/json")
        try:
            with opener.open(req, timeout=120) as r:
                raw = r.read().decode("utf-8")
                try:
                    return r.status, json.loads(raw)
                except json.JSONDecodeError:
                    return r.status, {"_raw": raw[:500]}
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8", errors="replace")
            try:
                return e.code, json.loads(raw)
            except json.JSONDecodeError:
                return e.code, {"_raw": raw[:500]}

    status, body = call(
        "POST", "/rest/login", {"emailOrLdapLoginId": email, "password": password}
    )
    print(f"login -> HTTP {status}")
    if status != 200:
        print("GAGAL login:", json.dumps(body, ensure_ascii=False)[:400])
        return 1

    # --- Siapkan nodes dari file repo (sumber kebenaran) ---
    wf_file = json.loads(WORKFLOW_FILE.read_text(encoding="utf-8"))
    target_name = wf_file.get("name", "")
    nodes = wf_file.get("nodes", [])

    mode_found = None
    for node in nodes:
        if node.get("name") == "Picu Crawler":
            params = node["parameters"]
            body_str = params.get("jsonBody", "")
            body_str = body_str.replace('"mode": "headless"', '"mode": "headed"')
            params["jsonBody"] = body_str
            try:
                mode_found = json.loads(body_str).get("mode")
            except json.JSONDecodeError:
                mode_found = "?"
            print(f"Picu Crawler: mode di file repo = {mode_found}")

    if mode_found is None:
        print("GAGAL: node 'Picu Crawler' tidak ditemukan di file workflow.")
        return 1

    # --- Cari ID workflow secara dinamis bila tidak ditentukan ---
    wf_id = args.workflow_id
    if not wf_id:
        status, wf_list_raw = call("GET", "/rest/workflows")
        if status != 200:
            print(f"GAGAL mengambil daftar workflow: HTTP {status}")
            return 1
        wf_list = unwrap(wf_list_raw)
        if not isinstance(wf_list, list):
            print("GAGAL: format daftar workflow tidak dikenali.")
            return 1
        matched = next((w for w in wf_list if w.get("name") == target_name), None)
        if not matched:
            print(
                f"GAGAL: workflow '{target_name}' belum ditemukan di n8n. "
                "Impor dulu workflows/rs_surabaya_sentiment_workflow.json."
            )
            return 1
        wf_id = str(matched["id"])
        print(f"Workflow ditemukan: {target_name} (id={wf_id})")

    # --- Ambil workflow live ---
    status, cur_raw = call("GET", f"/rest/workflows/{wf_id}")
    if status != 200:
        print(f"GAGAL ambil workflow {wf_id}: HTTP {status}")
        return 1
    cur = unwrap(cur_raw)
    was_active = bool(cur.get("active"))
    print(f"workflow aktif sekarang: {was_active}")

    for node in cur.get("nodes", []):
        if node.get("name") == "Picu Crawler":
            try:
                live_mode = json.loads(node["parameters"].get("jsonBody", "{}")).get("mode")
            except json.JSONDecodeError:
                live_mode = "?"
            print(f"Picu Crawler: mode LIVE sekarang = {live_mode}")

    # --- PATCH workflow ---
    payload = {
        "name": target_name or cur.get("name"),
        "nodes": nodes,
        "connections": wf_file.get("connections") or cur.get("connections"),
        "settings": wf_file.get("settings") or cur.get("settings", {}),
        "staticData": cur.get("staticData"),
    }
    status, res = call("PATCH", f"/rest/workflows/{wf_id}", payload)
    print(f"PATCH workflow -> HTTP {status}")
    if status not in (200, 201):
        print("Respons:", json.dumps(res, ensure_ascii=False)[:600])
        return 1

    updated = unwrap(res)
    version_id = updated.get("versionId")
    print(f"versionId baru: {version_id}")

    for node in updated.get("nodes", []):
        if node.get("name") == "Picu Crawler":
            try:
                new_mode = json.loads(node["parameters"].get("jsonBody", "{}")).get("mode")
            except json.JSONDecodeError:
                new_mode = "?"
            print(f"Picu Crawler: mode setelah PATCH = {new_mode}")
            if new_mode != "headed":
                print("GAGAL: mode tidak berubah menjadi headed.")
                return 1

    if not was_active:
        print("Workflow sedang tidak aktif; tidak perlu aktivasi ulang.")
        return 0

    time.sleep(2)

    # --- Aktivasi ulang agar trigger memakai versi baru ---
    status, act_raw = call(
        "POST",
        f"/rest/workflows/{wf_id}/activate",
        {
            "versionId": version_id,
            "name": updated.get("name"),
            "description": "Crawl mode headed + sortir Terbaru",
        },
    )
    act = unwrap(act_raw)
    print(f"activate -> HTTP {status}")
    if status == 200:
        print("OK: workflow aktif dengan mode headed.")
        print("  activeVersionId:", act.get("activeVersionId"))
        print("  triggerCount   :", act.get("triggerCount"))
        return 0

    print("Respons activate:", json.dumps(act, ensure_ascii=False)[:500])
    return 1


if __name__ == "__main__":
    sys.exit(main())
