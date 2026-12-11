<#
Cek lingkungan Windows & prasyarat proyek Analitik Sentimen 21 RS Surabaya Timur.
Jalankan di PowerShell: .\scripts\check_env.ps1
#>

$ErrorActionPreference = "SilentlyContinue"
$projectDir = Split-Path -Parent $PSScriptRoot
$results = @()

function Add-Check($comp, $status, $ver, $note) {
    $script:results += [PSCustomObject]@{
        Komponen = $comp
        Status   = $status
        Versi    = $ver
        Catatan  = $note
    }
}

# Baca variabel dari .env bila tersedia (tanpa mencetak nilai rahasia)
$envMap = @{}
$envFile = Join-Path $projectDir ".env"
if (Test-Path $envFile) {
    foreach ($raw in Get-Content $envFile -Encoding UTF8) {
        $line = $raw.Trim()
        if (-not $line -or $line.StartsWith("#") -or ($line -notmatch "=")) { continue }
        $parts = $line.Split("=", 2)
        $k = $parts[0].Trim()
        $v = $parts[1].Trim().Trim('"').Trim("'")
        $envMap[$k] = $v
    }
}

# 1. Python & pip
$pyVer = (python --version 2>&1)
if ($LASTEXITCODE -eq 0) {
    Add-Check "Python" "ADA" "$pyVer" "Minimal Python 3.10"
} else {
    Add-Check "Python" "TIDAK" "-" "Install Python 3.10+ dari python.org"
}

$pipVer = (python -m pip --version 2>&1)
if ($LASTEXITCODE -eq 0) {
    Add-Check "pip" "ADA" "$pipVer" ""
} else {
    Add-Check "pip" "TIDAK" "-" "Pastikan pip aktif bersama Python"
}

# 2. Docker Desktop & daemon
$dockerVer = (docker --version 2>&1)
if ($LASTEXITCODE -eq 0) {
    docker ps *> $null
    if ($LASTEXITCODE -eq 0) {
        Add-Check "Docker Desktop" "ADA" "$dockerVer" "Daemon aktif"
    } else {
        Add-Check "Docker Desktop" "ADA" "$dockerVer" "Daemon BELUM hidup; buka Docker Desktop"
    }
} else {
    Add-Check "Docker Desktop" "TIDAK" "-" "Install Docker Desktop for Windows"
}

# 3. Node.js (opsional)
$nodeVer = (node --version 2>&1)
if ($LASTEXITCODE -eq 0) {
    Add-Check "Node.js" "ADA" "$nodeVer" "Opsional"
} else {
    Add-Check "Node.js" "TIDAK" "-" "Opsional, tidak wajib"
}

# 4. Google Chrome (cek 3 lokasi instalasi standar)
$chromeCandidates = @(
    "C:\Program Files\Google\Chrome\Application\chrome.exe",
    "C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    (Join-Path $env:LOCALAPPDATA "Google\Chrome\Application\chrome.exe")
)
$chromePath = $chromeCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if ($chromePath) {
    $cVer = (Get-Item $chromePath).VersionInfo.ProductVersion
    Add-Check "Google Chrome" "ADA" "$cVer" "$chromePath"
} else {
    Add-Check "Google Chrome" "TIDAK" "-" "Dibutuhkan untuk mode --login crawler Google Maps"
}

# 5. Cek port 5433, 5678, 8086, 20128
foreach ($port in @(5433, 5678, 8086, 20128)) {
    $conn = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    if ($conn) {
        $proc = Get-Process -Id $conn[0].OwningProcess
        Add-Check "Port $port" "TERPAKAI" "PID $($conn[0].OwningProcess)" "Proses: $($proc.ProcessName)"
    } else {
        Add-Check "Port $port" "KOSONG" "-" "Siap dipakai (20128 wajib aktif untuk 9Router)"
    }
}

# 6. Power BI Desktop (Store lalu installer)
$pbiStore = Get-AppxPackage *PowerBI*
$pbiExe = "C:\Program Files\Microsoft Power BI Desktop\bin\PBIDesktop.exe"
if ($pbiStore) {
    Add-Check "Power BI Desktop" "ADA" "$($pbiStore.Version)" "Versi Microsoft Store"
} elseif (Test-Path $pbiExe) {
    $pVer = (Get-Item $pbiExe).VersionInfo.ProductVersion
    Add-Check "Power BI Desktop" "ADA" "$pVer" "Versi Installer"
} else {
    Add-Check "Power BI Desktop" "TIDAK" "-" "Dibutuhkan untuk membuka dashboard/Dashboard_RS_Surabaya.pbip"
}

# 7. Cek 9Router /v1/models (pakai ROUTER_API_KEY & MODEL_ID dari env / .env)
$routerKey = if ($env:ROUTER_API_KEY) { $env:ROUTER_API_KEY } elseif ($envMap.ContainsKey("ROUTER_API_KEY")) { $envMap["ROUTER_API_KEY"] } else { "" }
$targetModel = if ($env:MODEL_ID) { $env:MODEL_ID } elseif ($envMap.ContainsKey("MODEL_ID")) { $envMap["MODEL_ID"] } else { "cbai/deepseek-v4.1-flash" }
try {
    $headers = @{}
    if ($routerKey) { $headers["Authorization"] = "Bearer $routerKey" }
    $models = Invoke-RestMethod -Uri "http://127.0.0.1:20128/v1/models" -Headers $headers -TimeoutSec 5
    $ids = ($models.data | ForEach-Object { $_.id }) -join ", "
    $hasTarget = $ids -match [regex]::Escape($targetModel)
    if ($hasTarget) { $targetNote = "Target ditemukan" } else { $targetNote = "Target ($targetModel) tidak ada" }
    Add-Check "9Router (/v1/models)" "ADA" $targetNote "Model: $ids"
} catch {
    $note = if ($routerKey) { "Pastikan 9Router aktif di port 20128 & ROUTER_API_KEY valid" } else { "Pastikan 9Router aktif di port 20128 (isi ROUTER_API_KEY di .env jika butuh auth)" }
    Add-Check "9Router (/v1/models)" "TIDAK" "-" $note
}

$results | Format-Table -AutoSize

Write-Host "`nUntuk membuat virtual environment & memasang dependensi:" -ForegroundColor Cyan
Write-Host "  python -m venv .venv"
Write-Host "  .\.venv\Scripts\python.exe -m pip install -r requirements.txt"
Write-Host "  .\.venv\Scripts\python.exe -m playwright install chromium"
