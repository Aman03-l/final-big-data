<#
Backup zip proyek ke folder Backups (di luar repo) dan verifikasi integritas proyek.
CATATAN KEAMANAN: Jika file .env ada di folder proyek, zip backup ikut memuatnya.
Simpan pribadi, JANGAN dibagikan atau di-upload ke publik.
Skrip ini TIDAK menghapus file apa pun secara otomatis.
#>

param(
    [string]$ProjectDir = (Split-Path -Parent $PSScriptRoot),
    [string]$BackupRoot = (Join-Path (Split-Path -Parent (Split-Path -Parent $PSScriptRoot)) "Backups")
)

$ErrorActionPreference = "Stop"
New-Item -ItemType Directory -Force -Path $BackupRoot | Out-Null

$ts = Get-Date -Format "yyyyMMdd-HHmmss"
$zipPath = Join-Path $BackupRoot "fp-bigdata-backup-$ts.zip"

# Kecualikan folder besar / cache yang bisa dibuat ulang:
$excluded = @(".venv", "__pycache__", ".browser_profile")
$itemsToZip = Get-ChildItem -Path $ProjectDir -Force | Where-Object {
    $_.Name -notin $excluded
}

Write-Host "Membuat backup ke $zipPath ..." -ForegroundColor Cyan
Compress-Archive -Path $itemsToZip.FullName -DestinationPath $zipPath -CompressionLevel Optimal
$zipSizeMB = [math]::Round((Get-Item $zipPath).Length / 1MB, 2)
Write-Host "Backup selesai: $zipPath ($zipSizeMB MB)" -ForegroundColor Green
if (Test-Path (Join-Path $ProjectDir ".env")) {
    Write-Host "PERINGATAN: Zip ini memuat .env (berisi password/token). Simpan pribadi!" -ForegroundColor Yellow
}

# Cek kandidat file sementara/percobaan untuk ditanyakan sebelum dihapus
Write-Host "`nKandidat folder/file sementara yang ditemukan:" -ForegroundColor Cyan
$tempItems = Get-ChildItem -Path $ProjectDir -Recurse -Force -ErrorAction SilentlyContinue | Where-Object {
    $_.FullName -notlike "*\.venv\*" -and $_.FullName -notlike "*\.git\*" -and (
        $_.Name -eq "__pycache__" -or $_.Name -like "Test*.Report" -or $_.Name -like "sample_test_*"
    )
}
if ($tempItems) {
    $tempItems | Select-Object FullName
} else {
    Write-Host "  (tidak ada)" -ForegroundColor Green
}

# Verifikasi integritas konfigurasi & import modul
Push-Location $ProjectDir
try {
    if (Test-Path (Join-Path $ProjectDir ".env")) {
        Write-Host "`nMemverifikasi docker compose config ..." -ForegroundColor Cyan
        docker compose config > $null
        if ($LASTEXITCODE -ne 0) {
            throw "docker compose config gagal (exit code $LASTEXITCODE)"
        }
        Write-Host "docker compose config: OK" -ForegroundColor Green
    } else {
        Write-Host "`nMelewati docker compose config (.env belum dibuat)." -ForegroundColor Yellow
    }

    $pyExe = Join-Path $ProjectDir ".venv\Scripts\python.exe"
    if (-not (Test-Path $pyExe)) { $pyExe = "python" }

    Write-Host "Memverifikasi import Python (tidak boleh menyalakan server) ..." -ForegroundColor Cyan
    & $pyExe -c "import sys; sys.path.insert(0, 'src'); import env_utils, ai_sentiment_pipeline, export_dataset, generate_pbip_project, scrape_all_real_maps, scraper_service; print('Import OK')"
    if ($LASTEXITCODE -ne 0) {
        throw "Verifikasi import Python gagal (exit code $LASTEXITCODE)"
    }
} finally {
    Pop-Location
}
