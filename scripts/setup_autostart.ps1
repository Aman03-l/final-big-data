<#
Setup & verifikasi autostart scraper_service.py (Task Scheduler / HKCU Run) serta cek sleep AC/Lid.
Skrip ini HANYA melaporkan setelan powercfg dan TIDAK mengubahnya tanpa persetujuan Anda.
#>

param(
    [string]$ProjectDir = (Split-Path -Parent $PSScriptRoot),
    [switch]$RegisterScraperTask
)

Write-Host "=== 1. CEK AUTOSTART HKCU RUN ===" -ForegroundColor Cyan
Get-ItemProperty "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run"

Write-Host "`n=== 2. CEK RESTART POLICY CONTAINER DOCKER ===" -ForegroundColor Cyan
docker inspect --format '{{.Name}}: {{.HostConfig.RestartPolicy.Name}}' big-data-db big-data 2>&1

Write-Host "`n=== 3. CEK SETELAN SLEEP AC & TUTUP LAYAR (READ-ONLY) ===" -ForegroundColor Cyan
powercfg /query SCHEME_CURRENT SUB_SLEEP STANDBYIDLE
powercfg /query SCHEME_CURRENT SUB_BUTTONS LIDACTION
Write-Host "`nSaran (JALANKAN MANUAL HANYA JIKA ANDA SETUJU):" -ForegroundColor Yellow
Write-Host "  powercfg /change standby-timeout-ac 0"
Write-Host "  powercfg /change hibernate-timeout-ac 0"

if ($RegisterScraperTask) {
    $pythonw = Join-Path $ProjectDir ".venv\Scripts\pythonw.exe"
    $scriptPath = Join-Path $ProjectDir "src\scraper_service.py"
    if (-not (Test-Path $pythonw)) {
        throw "Tidak menemukan $pythonw. Buat virtual environment dulu: python -m venv .venv"
    }

    $taskOk = $false
    try {
        $action = New-ScheduledTaskAction -Execute $pythonw -Argument "`"$scriptPath`"" -WorkingDirectory $ProjectDir
        $trigger = New-ScheduledTaskTrigger -AtLogOn
        $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Days 0)
        Register-ScheduledTask -TaskName "BigData_ScraperService_8086" -Action $action -Trigger $trigger -Settings $settings -Force -ErrorAction Stop | Out-Null
        $taskOk = $true
        Write-Host "`nTask Scheduler 'BigData_ScraperService_8086' terdaftar (At log on, pythonw dari .venv)." -ForegroundColor Green
    } catch {
        Write-Host "`nTask Scheduler butuh Administrator (ditolak: $($_.Exception.Message.Trim()))" -ForegroundColor Yellow
    }

    if (-not $taskOk) {
        # Fallback tanpa hak admin: entri HKCU\...\Run (hidup saat user login, sama efeknya dengan At log on)
        $runKey = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run"
        $runValue = "`"$pythonw`" `"$scriptPath`""
        New-ItemProperty -Path $runKey -Name "BigData_ScraperService_8086" -Value $runValue -PropertyType String -Force | Out-Null
        $check = (Get-ItemProperty $runKey)."BigData_ScraperService_8086"
        if ($check -eq $runValue) {
            Write-Host "Fallback terpasang: HKCU Run 'BigData_ScraperService_8086' -> $runValue" -ForegroundColor Green
        } else {
            throw "Gagal menulis entri HKCU Run."
        }
    }

    Write-Host "Catatan celah: autostart baru hidup setelah ada user login pasca-reboot." -ForegroundColor Yellow
} else {
    Write-Host "`nUntuk mendaftarkan autostart scraper_service.py, jalankan dengan -RegisterScraperTask" -ForegroundColor Cyan
}
