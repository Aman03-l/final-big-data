"""HTTP service lokal untuk memicu crawler Google Maps dari container n8n.

Spesifikasi:
- Port 8086, bind 0.0.0.0 (agar container Docker menjangkau via host.docker.internal).
- Stdlib murni (http.server.ThreadingHTTPServer), tanpa Flask/FastAPI.
- Autentikasi header X-Token (= SCRAPER_TOKEN di .env) untuk /status dan /scrape.
- Guard if __name__ == "__main__": agar import modul saat verifikasi tidak menyalakan server.
- Override log_message ke file logs/scraper_service.log agar aman dijalankan pythonw.exe.

Panel kontrol manual:
- GET /            -> halaman kontrol web (tombol "Jalankan Scraper Manual").
- GET /log         -> potongan log terakhir (untuk konsol live di halaman).
- Halaman & /log HANYA dilayani untuk loopback (127.0.0.1 / ::1), agar panel
  operator & log tidak bisa diakses dari luar host. Container n8n tetap memakai
  /scrape + header X-Token.
- CORS dibuka untuk endpoint API agar dashboard statis (file://) bisa memicu crawl.
"""

from __future__ import annotations

import hmac
import json
import os
import sys
import threading
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

_SRC_DIR = Path(__file__).resolve().parent
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from env_utils import load_env

BASE_DIR = _SRC_DIR.parent
LOG_DIR = BASE_DIR / "logs"
LOG_FILE = LOG_DIR / "scraper_service.log"
WIB = timezone(timedelta(hours=7))

# Profil Chrome yang menyimpan cookie login Google (dipakai crawler 12 jam).
BROWSER_PROFILE_DIR = BASE_DIR / ".browser_profile"

load_env(BASE_DIR / ".env")

# Ditangkap sekali di awal modul: `_execute_crawl` mengganti `sys.stdout`, dan
# `write_log` tidak boleh menulis ke stream pengganti itu (menyebabkan rekursi).
_REAL_STDOUT = sys.stdout

_crawl_lock = threading.Lock()
_log_lock = threading.Lock()
_last_state: dict[str, Any] = {
    "started_at": None,
    "finished_at": None,
    "result": None,
    "error": None,
}


def write_log(message: str) -> None:
    """Menulis log ber-timestamp ke file logs/scraper_service.log dan stdout bila tersedia.

    PENTING: `_execute_crawl` mengalihkan `sys.stdout` ke `_LogStream` yang
    memanggil `write_log`. Bila di sini kita menulis ke `sys.stdout` lagi,
    terjadi rekursi tak terbatas (pernah menyebabkan service hang total).
    Karena itu target stdout ditangkap SEKALI saat modul dimuat, bukan dibaca
    ulang dari `sys.stdout` pada setiap pemanggilan.
    """
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(WIB).strftime("%Y-%m-%d %H:%M:%S%z")
    line = f"[{ts}] {message}"
    with _log_lock:
        with LOG_FILE.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
        if _REAL_STDOUT is not None:
            try:
                print(line, file=_REAL_STDOUT, flush=True)
            except Exception:
                pass


def _get_expected_token() -> str:
    load_env(BASE_DIR / ".env")
    return os.environ.get("SCRAPER_TOKEN", "")


def _tail_log(max_lines: int = 60) -> str:
    """Mengambil `max_lines` baris terakhir dari log service (untuk konsol live)."""
    try:
        if not LOG_FILE.exists():
            return ""
        with LOG_FILE.open("r", encoding="utf-8", errors="replace") as f:
            lines = f.readlines()
        return "".join(lines[-max_lines:])
    except Exception as exc:  # pragma: no cover - defensif
        return f"(gagal membaca log: {exc})"


CONTROL_PANEL_HTML = """<!DOCTYPE html>
<html lang="id">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Kontrol Scraper — 21 RS Surabaya Timur</title>
<style>
  :root {
    --bg: #0b0e14;
    --panel: #141a24;
    --line: #263043;
    --text: #e6edf7;
    --muted: #8b9bb4;
    --accent: #4cc2ff;
    --ok: #35d07f;
    --warn: #ffb84d;
    --bad: #ff6b6b;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0; padding: 32px 20px 56px;
    background: radial-gradient(1100px 520px at 12% -10%, #16243a 0%, var(--bg) 55%);
    color: var(--text);
    font: 15px/1.6 "Segoe UI", system-ui, -apple-system, sans-serif;
    min-height: 100vh;
  }
  .wrap { max-width: 940px; margin: 0 auto; }
  header { margin-bottom: 26px; }
  .eyebrow {
    font-size: 11px; letter-spacing: .18em; text-transform: uppercase;
    color: var(--accent); font-weight: 700; margin-bottom: 8px;
  }
  h1 { font-size: clamp(22px, 3vw, 30px); margin: 0 0 8px; letter-spacing: -.02em; }
  .sub { color: var(--muted); margin: 0; max-width: 62ch; }
  .card {
    background: var(--panel); border: 1px solid var(--line);
    border-radius: 14px; padding: 22px; margin-bottom: 18px;
  }
  .row { display: flex; flex-wrap: wrap; gap: 14px; align-items: flex-end; }
  label { display: block; font-size: 12px; text-transform: uppercase;
          letter-spacing: .08em; color: var(--muted); margin-bottom: 6px; font-weight: 600; }
  input[type=number], select {
    background: #0d131c; color: var(--text); border: 1px solid var(--line);
    border-radius: 9px; padding: 10px 12px; font-size: 15px; min-width: 150px;
    font-family: inherit;
  }
  input[type=number]:focus, select:focus { outline: 2px solid var(--accent); outline-offset: 1px; }
  button {
    border: 0; border-radius: 10px; padding: 12px 22px; font-size: 15px;
    font-weight: 700; font-family: inherit; cursor: pointer;
    background: linear-gradient(180deg, #5ecbff, #2ba6e0); color: #04202e;
    transition: transform .12s ease, filter .12s ease;
  }
  button:hover:not(:disabled) { transform: translateY(-1px); filter: brightness(1.07); }
  button:disabled { opacity: .45; cursor: not-allowed; }
  button.ghost {
    background: transparent; color: var(--text); border: 1px solid var(--line);
    font-weight: 600; padding: 10px 16px; font-size: 14px;
  }
  .statusbar { display: flex; align-items: center; gap: 10px; font-size: 14px; }
  .dot { width: 9px; height: 9px; border-radius: 50%; background: var(--muted); flex: none; }
  .dot.busy { background: var(--warn); animation: pulse 1.1s infinite; }
  .dot.idle { background: var(--ok); }
  .dot.err  { background: var(--bad); }
  @keyframes pulse { 0%,100% { opacity: 1; } 50% { opacity: .25; } }
  .meta { display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
          gap: 12px; margin-top: 18px; }
  .stat { background: #0d131c; border: 1px solid var(--line); border-radius: 10px; padding: 12px 14px; }
  .stat .k { font-size: 11px; letter-spacing: .08em; text-transform: uppercase; color: var(--muted); }
  .stat .v { font-size: 19px; font-weight: 700; margin-top: 3px; font-variant-numeric: tabular-nums; }
  pre {
    margin: 0; padding: 16px; background: #070a10; border: 1px solid var(--line);
    border-radius: 10px; height: 300px; overflow: auto;
    font: 12.5px/1.55 "Cascadia Mono", Consolas, monospace;
    color: #b9c8de; white-space: pre-wrap; word-break: break-word;
  }
  .hint { font-size: 12.5px; color: var(--muted); margin-top: 12px; }
  .hint code { background: #0d131c; padding: 2px 6px; border-radius: 5px; color: var(--accent); }
  .err { color: var(--bad); font-weight: 600; }
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div class="eyebrow">Analitik Sentimen · 21 RS Surabaya Timur</div>
    <h1>Kontrol Scraper Manual</h1>
    <p class="sub">
      Picu pengambilan ulasan Google Maps kapan saja tanpa menunggu jadwal 12 jam.
      Ulasan diambil dari urutan <strong>Terbaru</strong> memakai sesi login Google yang tersimpan.
    </p>
  </header>

  <div class="card">
    <div class="row">
      <div>
        <label for="limit">Ulasan per rumah sakit</label>
        <input id="limit" type="number" min="1" max="200" value="10">
      </div>
      <div>
        <label for="mode">Mode browser</label>
        <select id="mode">
          <option value="headed" selected>Headed (wajib untuk Terbaru)</option>
          <option value="headless">Headless (cepat, maks 8 kartu)</option>
          <option value="both">Keduanya</option>
        </select>
      </div>
      <button id="run">Jalankan Scraper Manual</button>
      <button id="refresh" class="ghost">Segarkan status</button>
      <button id="set-token" class="ghost">Atur token</button>
    </div>
    <div class="hint">
      Mode <strong>headed</strong> membuka Chrome di luar layar (±30–60 detik per RS, total ±12 menit untuk 21 RS).
      Mode headless lebih cepat tetapi Google membatasi 8 kartu dan mengabaikan sortir Terbaru.
    </div>
  </div>

  <div class="card">
    <div class="statusbar">
      <span id="dot" class="dot"></span>
      <span id="state">Memeriksa status…</span>
    </div>
    <div class="meta">
      <div class="stat"><div class="k">Ditemukan</div><div class="v" id="found">–</div></div>
      <div class="stat"><div class="k">Baru disimpan</div><div class="v" id="inserted">–</div></div>
      <div class="stat"><div class="k">Duplikat dilewati</div><div class="v" id="skipped">–</div></div>
      <div class="stat"><div class="k">Error</div><div class="v" id="errors">–</div></div>
      <div class="stat"><div class="k">Selesai</div><div class="v" id="finished" style="font-size:13px">–</div></div>
    </div>
  </div>

  <div class="card">
    <label>Log service (10 detik terakhir)</label>
    <pre id="log">memuat…</pre>
  </div>
</div>

<script>
const TOKEN_KEY = "scraperToken";
let token = localStorage.getItem(TOKEN_KEY) || "";
let timer = null;

const $ = (id) => document.getElementById(id);

function fmtTime(iso) {
  if (!iso) return "–";
  try { return new Date(iso).toLocaleString("id-ID", { dateStyle: "short", timeStyle: "short" }); }
  catch { return iso; }
}

function setState(kind, text) {
  $("dot").className = "dot " + kind;
  $("state").textContent = text;
}

function renderStatus(data) {
  const busy = !!data.busy;
  const last = data.last_run || {};
  const res = last.result;

  $("run").disabled = busy;
  $("run").textContent = busy ? "Sedang berjalan…" : "Jalankan Scraper Manual";

  if (busy) {
    setState("busy", "Crawler sedang berjalan — jangan tutup halaman ini.");
  } else if (last.error) {
    setState("err", "Run terakhir gagal: " + last.error);
  } else if (res) {
    setState("idle", "Siap. Run terakhir selesai " + fmtTime(last.finished_at) + ".");
  } else {
    setState("idle", "Siap. Belum ada run manual pada sesi service ini.");
  }

  $("found").textContent = res ? (res.total_found ?? "–") : "–";
  $("inserted").textContent = res ? (res.total_inserted ?? "–") : "–";
  $("skipped").textContent = res ? (res.total_skipped ?? "–") : "–";
  const errs = res && res.errors ? res.errors.length : (last.error ? 1 : 0);
  $("errors").textContent = res ? errs : "–";
  $("finished").textContent = fmtTime(last.finished_at);
  return busy;
}

async function api(path, options = {}) {
  const headers = Object.assign({}, options.headers || {});
  if (token) headers["X-Token"] = token;
  return fetch(path, Object.assign({}, options, { headers }));
}

async function askToken() {
  const input = prompt("Masukkan SCRAPER_TOKEN (ada di file .env):", token);
  if (input === null) return false;
  token = input.trim();
  if (token) {
    localStorage.setItem(TOKEN_KEY, token);
  } else {
    localStorage.removeItem(TOKEN_KEY);
  }
  return !!token;
}

function schedulePoll(busy) {
  if (timer) clearInterval(timer);
  timer = setInterval(refresh, busy ? 3000 : 10000);
}

async function refresh() {
  try {
    const res = await api("/status", { cache: "no-store" });
    if (res.status === 401) {
      setState("err", "Token belum diisi atau salah. Klik 'Atur token' untuk memasukkan SCRAPER_TOKEN.");
      $("run").disabled = false;
      return false;
    }
    if (!res.ok) throw new Error("Gagal membaca status (HTTP " + res.status + ").");
    const data = await res.json();
    const busy = renderStatus(data);
    schedulePoll(busy);
    const logRes = await fetch("/log?t=" + Date.now());
    if (logRes.ok) {
      const text = await logRes.text();
      const box = $("log");
      const atBottom = box.scrollTop + box.clientHeight >= box.scrollHeight - 40;
      box.textContent = text || "(belum ada log)";
      if (atBottom) box.scrollTop = box.scrollHeight;
    }
    return busy;
  } catch (e) {
    setState("err", String(e.message || e));
    $("run").disabled = false;
    return false;
  }
}

async function run() {
  const limit = parseInt($("limit").value, 10);
  const mode = $("mode").value;
  if (!limit || limit < 1) { alert("Jumlah ulasan harus minimal 1."); return; }

  if (!token && !(await askToken())) return;

  $("run").disabled = true;
  $("run").textContent = "Memulai…";
  setState("busy", "Mengirim perintah ke crawler…");

  const payload = JSON.stringify({ limit_per_hospital: limit, mode: mode, async: true });
  try {
    let res = await api("/scrape", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: payload,
    });

    if (res.status === 401 && (await askToken())) {
      res = await api("/scrape", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: payload,
      });
    }

    if (res.status === 401) {
      setState("err", "Token salah atau belum diisi.");
    } else if (res.status === 409) {
      setState("busy", "Crawler lain sedang berjalan; memantau progres…");
    } else if (!res.ok) {
      const body = await res.json().catch(() => ({}));
      setState("err", "Gagal: " + (body.error || res.status));
    } else {
      setState("busy", "Crawl dimulai di latar belakang; memantau progres…");
    }
  } catch (e) {
    setState("err", String(e.message || e));
  } finally {
    await refresh();
  }
}

$("run").addEventListener("click", run);
$("refresh").addEventListener("click", refresh);
$("set-token").addEventListener("click", async () => {
  if (await askToken()) await refresh();
});
refresh();
timer = setInterval(refresh, 10000);
</script>
</body>
</html>
"""



class ScraperHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        """Override bawaan BaseHTTPRequestHandler agar tidak menulis ke sys.stderr (pythonw safe)."""
        client = self.client_address[0] if self.client_address else "-"
        write_log(f"{client} - {format % args}")

    def _send_json(self, status_code: int, payload: dict[str, Any]) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self._send_cors_headers()
        self.end_headers()
        self.wfile.write(raw)

    def _send_text(self, status_code: int, text: str, content_type: str) -> None:
        raw = text.encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", f"{content_type}; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self._send_cors_headers()
        self.end_headers()
        self.wfile.write(raw)

    def _send_cors_headers(self) -> None:
        """Membuka CORS untuk endpoint API.

        Dashboard HTML statis dibuka lewat `file://` (origin `null`), sehingga
        tanpa header ini tombol manual di dashboard akan diblokir browser.
        Halaman kontrol (`/`) sendiri tetap dibatasi loopback, jadi membuka CORS
        tidak menambah permukaan serangan yang berarti: pemanggil tetap butuh
        header X-Token yang benar.
        """
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Token")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")

    def _is_loopback(self) -> bool:
        """True bila permintaan datang dari mesin ini sendiri lewat localhost.

        Halaman kontrol dan /log hanya untuk operator di mesin ini. Dua syarat
        dipakai sekaligus:

        1. Alamat klien adalah loopback. Docker Desktop mem-NAT koneksi
           container sehingga alamat klien ikut terlihat sebagai 127.0.0.1 —
           karena itu syarat ini saja tidak cukup.
        2. Header `Host` menunjuk ke localhost. Container n8n memanggil
           `host.docker.internal:8086`, jadi permintaan container tetap ditolak
           meskipun alamat klien tampak loopback.

        Endpoint API (`/health`, `/status`, `/scrape`) tidak memakai aturan ini;
        endpoint itu dijaga header X-Token dan tetap bisa diakses container.
        """
        addr = (self.client_address[0] or "").strip()
        if addr not in ("127.0.0.1", "::1", "::ffff:127.0.0.1"):
            return False

        host = (self.headers.get("Host") or "").strip().lower()
        if host.startswith("["):
            end_bracket = host.find("]")
            hostname = host[: end_bracket + 1] if end_bracket != -1 else host
        else:
            hostname = host.rsplit(":", 1)[0] if ":" in host else host
        return hostname in ("127.0.0.1", "localhost", "[::1]", "::1")

    def _check_auth(self) -> bool:
        expected = _get_expected_token()
        provided = self.headers.get("X-Token", "")
        if not expected or not hmac.compare_digest(provided, expected):
            self._send_json(401, {"ok": False, "error": "Unauthorized: X-Token tidak valid"})
            return False
        return True

    def do_OPTIONS(self) -> None:  # noqa: N802
        """Preflight CORS untuk dashboard statis."""
        self.send_response(204)
        self._send_cors_headers()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self) -> None:  # noqa: N802
        path = self.path.split("?", 1)[0]

        if path == "/health":
            self._send_json(200, {"status": "ok", "busy": _crawl_lock.locked()})
            return

        if path == "/status":
            if not self._check_auth():
                return
            self._send_json(
                200,
                {
                    "busy": _crawl_lock.locked(),
                    "last_run": _last_state,
                    "profile_ready": BROWSER_PROFILE_DIR.exists(),
                },
            )
            return

        # --- Panel kontrol web (khusus mesin ini) ---
        if path in ("/", "/index.html"):
            if not self._is_loopback():
                self._send_json(403, {"ok": False, "error": "Panel kontrol hanya untuk localhost"})
                return
            self._send_text(200, CONTROL_PANEL_HTML, "text/html")
            return

        if path == "/log":
            if not self._is_loopback():
                self._send_json(403, {"ok": False, "error": "Log hanya untuk localhost"})
                return
            self._send_text(200, _tail_log(80), "text/plain")
            return

        self._send_json(404, {"ok": False, "error": "Endpoint tidak ditemukan"})

    def do_POST(self) -> None:  # noqa: N802
        path = self.path.split("?", 1)[0]
        if path != "/scrape":
            self._send_json(404, {"ok": False, "error": "Endpoint tidak ditemukan"})
            return

        if not self._check_auth():
            return

        try:
            content_len = int(self.headers.get("Content-Length", "0") or "0")
        except ValueError:
            self._send_json(400, {"ok": False, "error": "Header Content-Length tidak valid"})
            return
        if content_len < 0 or content_len > 1_048_576:
            self._send_json(413, {"ok": False, "error": "Ukuran body terlalu besar"})
            return
        body_data: dict[str, Any] = {}
        if content_len > 0:
            raw_body = self.rfile.read(content_len).decode("utf-8", errors="replace")
            try:
                parsed = json.loads(raw_body)
                if isinstance(parsed, dict):
                    body_data = parsed
            except json.JSONDecodeError:
                self._send_json(400, {"ok": False, "error": "Body JSON tidak valid"})
                return

        try:
            limit = body_data.get("limit_per_hospital")
            if limit is not None:
                limit = int(limit)
                if limit < 1:
                    self._send_json(400, {"ok": False, "error": "limit_per_hospital minimal 1"})
                    return

            mode = body_data.get("mode", "headed")
            if mode not in ("both", "headed", "headless"):
                self._send_json(400, {"ok": False, "error": "mode harus both/headed/headless"})
                return
        except (TypeError, ValueError):
            self._send_json(400, {"ok": False, "error": "limit_per_hospital harus angka"})
            return

        # `async: true` dipakai panel web: respons langsung kembali (202) dan
        # crawl berjalan di thread latar, sehingga browser tidak menggantung
        # 12 menit. n8n memakai mode sinkron (default) karena node berikutnya
        # membutuhkan `result` dari respons ini.
        is_async = bool(body_data.get("async")) or "async=1" in self.path

        if not _crawl_lock.acquire(blocking=False):
            write_log("POST /scrape ditolak (409): crawl sebelumnya masih berjalan")
            self._send_json(409, {"ok": False, "error": "Crawler sedang berjalan"})
            return

        _last_state["started_at"] = datetime.now(WIB).isoformat()
        _last_state["finished_at"] = None
        _last_state["error"] = None
        _last_state["result"] = None
        _last_state["limit_per_hospital"] = limit
        _last_state["mode"] = mode

        if is_async:
            thread = threading.Thread(
                target=_execute_crawl,
                args=(limit, mode),
                name="manual-crawl",
                daemon=True,
            )
            thread.start()
            self._send_json(
                202,
                {
                    "ok": True,
                    "accepted": True,
                    "message": "Crawl dimulai di latar belakang. Pantau lewat /status.",
                    "started_at": _last_state["started_at"],
                },
            )
            return

        # Mode sinkron (n8n): blokir sampai selesai lalu kembalikan hasil penuh.
        status, payload = _execute_crawl(limit, mode)
        self._send_json(status, payload)


def _execute_crawl(limit: int | None, mode: str) -> tuple[int, dict[str, Any]]:
    """Menjalankan crawl dan selalu melepas lock.

    Dipakai baik oleh jalur sinkron (n8n) maupun thread latar (panel web).
    Pemanggil WAJIB sudah memegang `_crawl_lock`.

    Stdout/stderr crawler dialihkan ke `logs/scraper_service.log` selama crawl,
    karena service berjalan lewat `pythonw.exe` yang membuang stdout. Tanpa ini
    panel web tidak bisa menampilkan progres per rumah sakit.
    """
    LOG_DIR.mkdir(parents=True, exist_ok=True)

    class _LogStream:
        """Stream tiruan yang menulis tiap baris ke log service."""

        def __init__(self) -> None:
            self._buffer = ""

        def write(self, text: str) -> int:
            if not text:
                return 0
            self._buffer += text
            while "\n" in self._buffer:
                line, self._buffer = self._buffer.split("\n", 1)
                line = line.rstrip()
                if line:
                    write_log(f"  {line}")
            return len(text)

        def flush(self) -> None:
            if self._buffer.strip():
                write_log(f"  {self._buffer.strip()}")
            self._buffer = ""

        def isatty(self) -> bool:
            return False

    stream = _LogStream()
    old_out, old_err = sys.stdout, sys.stderr

    try:
        write_log(f"Memulai crawl (limit_per_hospital={limit}, mode={mode})")

        # Import lazy agar /health tetap cepat saat service baru hidup.
        import scrape_all_real_maps

        # Pakai profil Chrome yang menyimpan cookie login Google, supaya
        # crawl membuka daftar ulasan penuh dan sortir "Terbaru" benar-benar
        # berlaku (bukan hanya 5-8 kartu "paling relevan").
        use_profile = BROWSER_PROFILE_DIR.exists()
        if use_profile:
            write_log(f"Profil login Google: {BROWSER_PROFILE_DIR}")
        else:
            write_log(
                "PERINGATAN: profil login belum ada; Google akan membatasi "
                "daftar ulasan. Jalankan: python src/scrape_all_real_maps.py --login"
            )

        sys.stdout = stream
        sys.stderr = stream
        try:
            result = scrape_all_real_maps.run_crawl_modes(
                limit_per_hospital=limit,
                mode=mode,
                profile_dir=BROWSER_PROFILE_DIR if use_profile else None,
            )
        finally:
            stream.flush()
            sys.stdout, sys.stderr = old_out, old_err

        _last_state["finished_at"] = datetime.now(WIB).isoformat()
        _last_state["result"] = result
        write_log(
            f"Crawl selesai: found={result.get('total_found')}, "
            f"inserted={result.get('total_inserted')}, errors={len(result.get('errors', []))}"
        )
        return 200, {"ok": True, "result": result}
    except Exception as exc:
        sys.stdout, sys.stderr = old_out, old_err
        _last_state["finished_at"] = datetime.now(WIB).isoformat()
        _last_state["error"] = str(exc)
        write_log(f"Crawl error (500): {exc}")
        return 500, {"ok": False, "error": str(exc)}
    finally:
        _crawl_lock.release()


def run_server(host: str = "0.0.0.0", port: int = 8086) -> None:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer((host, port), ScraperHandler)
    write_log(f"scraper_service berjalan di http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        write_log("scraper_service dihentikan (KeyboardInterrupt)")
    finally:
        server.server_close()


if __name__ == "__main__":
    run_server()
