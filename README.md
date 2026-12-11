# Analitik Sentimen Ulasan 21 Rumah Sakit Surabaya Timur

Proyek Big Data *end-to-end*: **crawl ulasan Google Maps → analisis sentimen AI (LLM lokal) → gudang data PostgreSQL → orkestrasi n8n 12 jam → dashboard Power BI**.

```mermaid
flowchart LR
    A["Google Maps (21 RS Surabaya Timur)"] -->|Playwright headed, sortir Terbaru| B["src/scraper_service.py (:8086)"]
    B -->|SHA-256 source_id, ON CONFLICT DO NOTHING| C[("PostgreSQL 16 (analytics)")]
    D["n8n 2.48.5 (0 10,22 * * *)"] -->|POST /scrape + X-Token| B
    D -->|Batch ulasan baru| E["9Router LLM Lokal (deepseek-v4.1-flash)"]
    E -->|Sentimen, skor, 6 aspek, ringkasan| C
    C -->|export_dataset & generate_excel| F["data_export/ (CSV, JSON, XLSX)"]
    F -->|Import model TMDL| G["Power BI Desktop (3 Halaman / 26 Visual)"]
```

| Ringkasan | Nilai |
|---|---|
| Rumah sakit | **21** (Surabaya Timur) |
| Total ulasan dianalisis | **428** |
| Rentang tanggal ulasan | `2021-12-11` → `2026-12-10` |
| Distribusi sentimen | **317 positif (74.1%) / 13 netral (3.0%) / 98 negatif (22.9%)** |
| Net Sentiment Score (NSS) | **+0.5117** |
| Rata-rata skor sentimen AI | **+0.4437** |
| Rata-rata rating bintang | **4.1542** |
| Aspek terburuk | `antrean_bpjs` (**−0.600**, 22 ulasan) |
| Aspek terbanyak | `pelayanan_nakes` (**312 ulasan**, +0.578) |

> **NSS = (positif − negatif) / total = (317 − 98) / 428 = +0.5117**

---

## 1. Struktur Proyek

```text
final-big-data/
├── dashboard/                              # Proyek Power BI Desktop (PBIP + TMDL + PBIR)
│   ├── Dashboard_RS_Surabaya.pbip          # Entry point Power BI Desktop
│   ├── Dashboard_RS_Surabaya.Report/       # 3 halaman, 26 visual (PBIR)
│   └── Dashboard_RS_Surabaya.SemanticModel/# 2 tabel, 10 measure DAX, relasi (TMDL)
│
├── data_export/                            # Dataset hasil analisis siap pakai
│   ├── dataset_powerbi_ready.xlsx          # Sumber Power BI (2 sheet: Ringkasan & Detail)
│   ├── dataset_hospital_sentiment_detail.csv   # 428 baris detail ulasan teranalisis
│   ├── dataset_hospital_summary.csv            # 21 baris ringkasan per RS
│   └── dataset_dashboard.json                  # Paket JSON summary + detail
│
├── src/                                    # Kode inti pipeline Big Data
│   ├── env_utils.py                        # Loader .env & konfigurasi DB (stdlib)
│   ├── scrape_all_real_maps.py             # Crawler Google Maps (Playwright, sortir Terbaru)
│   ├── ai_sentiment_pipeline.py            # Klasifikasi sentimen + 6 aspek via 9Router
│   ├── scraper_service.py                  # HTTP service :8086 (X-Token, lock 409, panel web)
│   ├── export_dataset.py                   # PostgreSQL → CSV + JSON
│   ├── generate_excel.py                   # PostgreSQL → Excel siap Power BI (2 sheet)
│   └── generate_pbip_project.py            # Generator proyek Power BI (PBIP/TMDL/PBIR)
│
├── sql/                                    # Skema database PostgreSQL
│   ├── 00-init.sql                         # Membuat database `analytics`
│   └── schema.sql                          # 3 tabel + index + 2 view + seed 21 RS
│
├── workflows/                              # Otomasi n8n
│   └── rs_surabaya_sentiment_workflow.json # Workflow 7 node (jadwal 12 jam)
│
├── scripts/                                # Utilitas, verifikasi, evaluasi, & setup
│   ├── check_env.ps1                       # Cek prasyarat lingkungan Windows
│   ├── seed_from_export.py                 # Muat ulang 428 ulasan dari data_export/ ke PostgreSQL
│   ├── fix_powerbi_path.py                 # Selaraskan path absolut Excel di model Power BI
│   ├── setup_n8n_credentials.py            # Buat & impor 3 credential n8n dari .env
│   ├── update_n8n_workflow_mode.py         # Sinkronkan mode workflow n8n (headed) via REST API
│   ├── verify_e2e.py                       # Verifikasi konsistensi end-to-end (DB & offline CSV)
│   ├── verify_newest_reviews.py            # Verifikasi urutan Terbaru DB vs Google Maps live
│   ├── blind_eval.py                       # Evaluasi akurasi AI berstrata (pelabelan buta)
│   ├── setup_autostart.ps1                 # Daftarkan autostart scraper_service (Windows)
│   └── backup_project.ps1                  # Backup zip proyek + validasi konfigurasi
│
├── docker-compose.yml                      # PostgreSQL 16 + n8n 2.48.5
├── requirements.txt                        # Dependensi Python
├── .env.example                            # Template konfigurasi lingkungan
├── .gitattributes                          # Normalisasi akhir baris (LF untuk SQL)
├── .gitignore                              # Blokir rahasia, cache, profil browser
└── LICENSE                                 # Lisensi MIT
```

---

## 2. Prasyarat

| Kebutuhan | Versi / Catatan |
|---|---|
| Windows 10/11 | Skrip PowerShell ditulis untuk Windows |
| Python | 3.10+ |
| Docker Desktop | Untuk PostgreSQL 16 + n8n 2.48.5 |
| Power BI Desktop | Versi terbaru (mendukung format PBIP) |
| Google Chrome | Untuk sesi login Google Maps (`--login`) |
| 9Router | Server LLM lokal di `http://127.0.0.1:20128` (hanya jika ingin analisis ulang / crawl baru) |

Cek prasyarat otomatis:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\check_env.ps1
```

---

## 3. Jalur Cepat (Langsung Review Dashboard & Dataset)

Dataset 428 ulasan teranalisis dari 21 rumah sakit **sudah tersedia lengkap** di `data_export/`. Untuk langsung membuka dashboard Power BI dan memverifikasi konsistensi data tanpa perlu crawl ulang:

```powershell
# 1. Verifikasi konsistensi seluruh dataset (CSV, JSON, XLSX) secara offline
python scripts\verify_e2e.py --from-csv

# 2. Selaraskan path absolut file Excel di model Power BI ke folder repo Anda
python scripts\fix_powerbi_path.py
```

Lalu buka **`dashboard/Dashboard_RS_Surabaya.pbip`** dengan Power BI Desktop:

1. Jika muncul dialog *"Trust this document?"*, pilih **Yes**.
2. Klik **Refresh** agar model `import` memuat data dari `data_export/dataset_powerbi_ready.xlsx`.
3. Klik **Save**.

---

## 4. Menjalankan Pipeline Lengkap (PostgreSQL + n8n + AI + Crawler)

### Langkah 1 — Clone & siapkan konfigurasi

```powershell
git clone https://github.com/Aman03-l/final-big-data.git
cd final-big-data
Copy-Item .env.example .env
notepad .env
```

Isi seluruh nilai di `.env`. Untuk membuat token acak:

```powershell
python -c "import secrets;print(secrets.token_urlsafe(36))"
```

> File `.env` **tidak pernah** masuk ke Git (sudah diblokir `.gitignore`).

### Langkah 2 — Pasang dependensi Python

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m playwright install chromium
```

### Langkah 3 — Nyalakan PostgreSQL & n8n

```powershell
docker compose up -d
docker compose ps
```

Tunggu hingga `big-data-db` berstatus **healthy** (±10–20 detik). Skema `analytics` beserta 21 rumah sakit di `dim_hospital` otomatis dibuat oleh `sql/00-init.sql` dan `sql/schema.sql`.

### Langkah 4 — Isi database (pilih salah satu)

**Opsi A — Muat 428 ulasan yang sudah teranalisis (disarankan untuk verifikasi cepat):**

```powershell
$env:PYTHONIOENCODING="utf-8"
.\.venv\Scripts\python.exe scripts\seed_from_export.py
```

Skrip ini idempoten (`source_id` SHA-256 + `ON CONFLICT DO NOTHING`), mengisi `analytics.raw_posts` dan `analytics.fact_sentiment` dari `data_export/dataset_hospital_sentiment_detail.csv`.

**Opsi B — Crawl ulang ulasan baru langsung dari Google Maps:**

```powershell
$env:PYTHONIOENCODING="utf-8"
# Pertama kali saja: login Google agar daftar ulasan & sortir Terbaru tidak dibatasi
.\.venv\Scripts\python.exe src\scrape_all_real_maps.py --login
.\.venv\Scripts\python.exe src\scrape_all_real_maps.py --check-login

# Jalankan crawler (wajib mode headed)
.\.venv\Scripts\python.exe src\scrape_all_real_maps.py --mode headed
```

Catatan penting crawler:

- **Wajib `--mode headed`.** Mode headless dibatasi Google maksimal 8 kartu dan mengabaikan sortir **Terbaru**.
- Profil login disimpan lokal di `.browser_profile/` (tidak di-commit).
- Hanya satu proses crawl boleh berjalan dalam satu waktu; permintaan paralel ditolak dengan HTTP `409`.

### Langkah 5 — Analisis sentimen AI (untuk ulasan baru yang belum dianalisis)

```powershell
$env:PYTHONIOENCODING="utf-8"
# Analisis semua ulasan dengan is_analyzed = false (default tanpa --all adalah --limit 10)
.\.venv\Scripts\python.exe src\ai_sentiment_pipeline.py --all
```

Pipeline memanggil 9Router (`cbai/deepseek-v4.1-flash`) dan mengklasifikasikan setiap ulasan ke sentimen (`positif` / `netral` / `negatif`), skor `[-1.0, +1.0]`, ringkasan 1 kalimat, serta 1 dari 6 aspek:

`pelayanan_nakes`, `antrean_bpjs`, `farmasi_obat`, `biaya_administrasi`, `kebersihan_fasilitas`, `lainnya`.

### Langkah 6 — Jalankan scraper service (untuk otomatisasi n8n & panel kontrol manual)

```powershell
.\.venv\Scripts\python.exe src\scraper_service.py
```

Service berjalan di `0.0.0.0:8086` agar container n8n bisa menjangkau lewat `http://host.docker.internal:8086/scrape` dengan header `X-Token`. Panel kontrol web (`http://127.0.0.1:8086/`) dan `/log` hanya dapat diakses dari `localhost`.

Untuk mendaftarkan autostart di Windows (Task Scheduler / HKCU Run):

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup_autostart.ps1 -RegisterScraperTask
```

### Langkah 7 — Impor workflow & credential n8n

1. Buka `http://localhost:5678` dan buat akun *owner* (catat email & password ke `N8N_BASIC_AUTH_USER` dan `N8N_BASIC_AUTH_PASSWORD` di `.env`).
2. **Workflows → Import from File** → pilih `workflows/rs_surabaya_sentiment_workflow.json`.
3. Siapkan **3 credential** (nama harus persis sama):

| Nama Credential | Tipe | Isi |
|---|---|---|
| `Postgres Analytics (postgres:5432)` | Postgres | host `postgres`, port `5432`, db `analytics`, user `n8n`, password = `POSTGRES_PASSWORD` |
| `Scraper Service X-Token` | Header Auth | Name `X-Token`, Value = `SCRAPER_TOKEN` |
| `9Router Bearer Auth` | Header Auth | Name `Authorization`, Value = `Bearer <ROUTER_API_KEY>` |

Atau buat file credential dari `.env` lalu impor langsung ke container `big-data`:

```powershell
$env:PYTHONIOENCODING="utf-8"
.\.venv\Scripts\python.exe scripts\setup_n8n_credentials.py --import-docker
```

4. Aktifkan workflow. Jadwal cron: **`0 10,22 * * *`** (10:00 & 22:00 WIB, setiap 12 jam).

Alur 7 node: `Jadwal 12 Jam` → `Picu Crawler` → `Ambil Ulasan Belum Dianalisis` → `Ada Ulasan?` → `Analisis 9Router` → `Parse & Validasi` → `Simpan Hasil`.

### Langkah 8 — Export dataset & Excel siap Power BI

```powershell
$env:PYTHONIOENCODING="utf-8"
.\.venv\Scripts\python.exe src\export_dataset.py
.\.venv\Scripts\python.exe src\generate_excel.py
```

> Kedua skrip dilengkapi pengaman: jika tabel PostgreSQL masih kosong (0 baris), ekspor otomatis dibatalkan agar tidak menimpa dataset `data_export/` yang sudah ada (pakai `--force` jika memang sengaja menimpa).

Berkas yang dihasilkan di `data_export/`:

- `dataset_hospital_sentiment_detail.csv` (428 baris detail ulasan)
- `dataset_hospital_summary.csv` (21 baris ringkasan per RS)
- `dataset_dashboard.json` (gabungan `summary` + `detail`)
- `dataset_powerbi_ready.xlsx` (2 sheet: `Ringkasan_RS` & `Detail_Ulasan_Pasien`, sumber Power BI)

### Langkah 9 — Buka dashboard Power BI

```powershell
.\.venv\Scripts\python.exe scripts\fix_powerbi_path.py
```

> **Wajib dijalankan sekali setelah clone/pindah folder.** Query M `File.Contents` di Power BI hanya menerima *path absolut*. Skrip ini memperbarui path Excel pada berkas `.tmdl` agar menunjuk ke folder repo Anda.

Buka **`dashboard/Dashboard_RS_Surabaya.pbip`** di Power BI Desktop → klik **Refresh** → **Save**.

**Isi dashboard (3 halaman / 26 visual):**

| Halaman | Isi Visual |
|---|---|
| 1. Ringkasan Eksekutif | 4 KPI (`Total Ulasan`, `% Ulasan Positif`, `% Ulasan Negatif`, `Net Sentiment Score`), 3 slicer (`Aspek`, `Jenis RS`, `Kecamatan`), bar chart NSS per RS (urut menurun), donut distribusi sentimen |
| 2. Analisis Akar Masalah | 2 KPI (`Ulasan Negatif`, `Rata Skor Sentimen AI`), bar jumlah ulasan per aspek, bar rata-rata skor AI per aspek, tabel ranking aspek (urut dari skor terburuk) |
| 3. Detail Ulasan & Ringkasan AI | 2 KPI (`Total Ulasan`, `Rata Bintang`), 2 slicer (`Rumah Sakit`, `Sentimen`), tabel detail 8 kolom beserta ringkasan AI (urut tanggal terbaru) |

### Langkah 10 — Verifikasi end-to-end

```powershell
$env:PYTHONIOENCODING="utf-8"
# Verifikasi terhadap PostgreSQL (memerlukan Langkah 3 & 4)
.\.venv\Scripts\python.exe scripts\verify_e2e.py

# Atau verifikasi offline langsung terhadap data_export/
python scripts\verify_e2e.py --from-csv
```

Nilai target verifikasi:

| Indikator | Nilai Target |
|---|---|
| `dim_hospital` | `21 (target: 21)` |
| `fact_sentiment` | `428 (cocok raw_posts: True)` |
| `is_analyzed = false` | `0` |
| `model parse_failed` | `0` |
| `label_score_mismatch` | `0` |
| `Distribusi sentimen` | `positif=317, netral=13, negatif=98` |
| `NSS total` | `+0.5117` |
| `Porsi aspek 'lainnya'` | `7.9%` (di bawah ambang 25%) |
| `Selisih v_hospital_summary vs raw_posts` | `0` |
| `STATUS VERIFIKASI` | `PASS` |

---

## 5. Skema Database

**Tabel (`schema analytics`)**

- `analytics.dim_hospital` — 21 rumah sakit Surabaya Timur (`name`, `hospital_type`, `hospital_class`, `area`, `address`)
- `analytics.raw_posts` — ulasan mentah + `source_id` SHA-256 deterministik (`UNIQUE (source, source_id)`), flag `is_analyzed`
- `analytics.fact_sentiment` — hasil analisis AI (`sentiment_label`, `sentiment_score`, `aspect`, `summary`, `model_version`), relasi 1:1 dengan `raw_posts`

**View Analitik**

- `analytics.v_hospital_sentiment_detail` — join 3 tabel siap ekspor (14 kolom, timestamp WIB)
- `analytics.v_hospital_summary` — agregat per rumah sakit (`total_ulasan`, `rata_rata_bintang`, `rata_skor_sentimen`, jumlah & persentase sentimen)

Cek cepat:

```powershell
docker exec big-data-db psql -U n8n -d analytics -c "SELECT nama_rumah_sakit, total_ulasan, rata_rata_bintang, rata_skor_sentimen FROM analytics.v_hospital_summary ORDER BY rata_skor_sentimen DESC LIMIT 5;"
```

---

## 6. Hasil Analisis

### Distribusi sentimen

| Sentimen | Jumlah | Porsi |
|---|---:|---:|
| Positif | 317 | 74.1% |
| Netral | 13 | 3.0% |
| Negatif | 98 | 22.9% |
| **Total** | **428** | **100.0%** |

### Skor rata-rata per aspek (diurutkan dari terburuk)

| Aspek | Ulasan | Porsi | Skor rata-rata AI |
|---|---:|---:|---:|
| `antrean_bpjs` | 22 | 5.1% | **−0.600** |
| `farmasi_obat` | 12 | 2.8% | −0.408 |
| `biaya_administrasi` | 15 | 3.5% | −0.263 |
| `lainnya` | 34 | 7.9% | +0.394 |
| `kebersihan_fasilitas` | 33 | 7.7% | +0.553 |
| `pelayanan_nakes` | 312 | 72.9% | +0.578 |

### Rumah sakit skor tertinggi & terendah

| Peringkat | Rumah Sakit | Ulasan | Rata Bintang | Skor Sentimen AI | % Positif / % Negatif |
|---|---|---:|---:|---:|---:|
| Tertinggi 1 | RS Royal Surabaya | 23 | 5.00 | +0.8552 | 100.0% / 0.0% |
| Tertinggi 2 | RSGM Nala Husada | 23 | 4.91 | +0.8030 | 95.7% / 0.0% |
| Tertinggi 3 | RS Husada Utama & RSIA Kendangsari MERR | 22 | 4.82 | +0.7859 | 95.5% / 4.6% |
| Terendah 3 | RSUD Dr. Soetomo | 25 | 3.24 | −0.0900 | 36.0% / 44.0% |
| Terendah 2 | RS Gotong Royong | 20 | 2.85 | −0.1585 | 40.0% / 55.0% |
| Terendah 1 | RS Universitas Airlangga (RSUA) | 17 | 1.94 | −0.7176 | 5.9% / 94.1% |

**Temuan utama:** Kualitas pelayanan tenaga kesehatan dinilai sangat baik (+0.578 dari 312 ulasan), tetapi **antrean BPJS** (−0.600), **farmasi & obat** (−0.408), dan **biaya & administrasi** (−0.263) menjadi titik keluhan utama sekaligus prioritas perbaikan operasional.
