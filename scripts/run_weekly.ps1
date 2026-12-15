<#
.SYNOPSIS
    Modüler 2. Beyin haftalık otonom çalıştırma betiği (PowerShell 5.1 / 7+ uyumlu).
.DESCRIPTION
    - Haftalık kilidi (`state/last_run_week.txt`) kontrol eder.
    - Süreç CPU önceliğini `BelowNormal` yapar.
    - `agy usage` ile Antigravity CLI oturumunu doğrular.
    - `src/run.py` çalıştırıp çıktıyı `logs/run_YYYY-Www.log` içine UTF-8 kaydeder.
    - Başarılı olursa (`exit 0`) ve git remote varsa `brain/` ve `modules/` değişikliklerini commit & push eder.
#>

param(
    [switch]$Force,
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"

[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"

$RootDir = Split-Path -Parent $PSScriptRoot
Set-Location $RootDir

try {
    $currentProc = [System.Diagnostics.Process]::GetCurrentProcess()
    $currentProc.PriorityClass = [System.Diagnostics.ProcessPriorityClass]::BelowNormal
} catch {
    Write-Warning "CPU önceliği BelowNormal olarak ayarlanamadı: $_"
}

$now = Get-Date
$cal = [System.Globalization.CultureInfo]::InvariantCulture.Calendar
$isoWeekNum = $cal.GetWeekOfYear($now, [System.Globalization.CalendarWeekRule]::FirstFourDayWeek, [System.DayOfWeek]::Monday)
$isoYear = $now.Year
if ($now.Month -eq 1 -and $isoWeekNum -ge 52) { $isoYear -= 1 }
if ($now.Month -eq 12 -and $isoWeekNum -eq 1) { $isoYear += 1 }
$WeekTag = "{0}-W{1:D2}" -f $isoYear, $isoWeekNum

$LockFile = Join-Path $RootDir "state\last_run_week.txt"
if (-not $Force -and -not $DryRun -and (Test-Path $LockFile)) {
    $LastWeek = (Get-Content -Path $LockFile -Encoding UTF8 -Raw).Trim()
    if ($LastWeek -eq $WeekTag) {
        Write-Output "[LOCK] $WeekTag haftası zaten tamamlandı. Tekrar çalıştırmak için -Force kullanın."
        exit 0
    }
}

$LogsDir = Join-Path $RootDir "logs"
if (-not (Test-Path $LogsDir)) {
    New-Item -ItemType Directory -Path $LogsDir -Force | Out-Null
}
$LogFile = Join-Path $LogsDir "run_$WeekTag.log"

function Write-Log {
    param([string]$Message)
    $line = "[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $Message
    Write-Output $line
    Add-Content -Path $LogFile -Value $line -Encoding UTF8
}

Write-Log "=== 2. Beyin Haftalık Motor Başlatıldı ($WeekTag, Priority=BelowNormal) ==="

# Python yolunu dinamik bul (.venv öncelikli)
$PythonExe = Join-Path $RootDir ".venv\Scripts\python.exe"
if (-not (Test-Path $PythonExe)) {
    $PythonExe = $null
    $localPyDir = Join-Path $env:LOCALAPPDATA "Programs\Python"
    if (Test-Path $localPyDir) {
        $latest = Get-ChildItem -Path $localPyDir -Directory -Filter "Python3*" | Sort-Object Name -Descending | Select-Object -First 1
        if ($latest) {
            $cand = Join-Path $latest.FullName "python.exe"
            if (Test-Path $cand) { $PythonExe = $cand }
        }
    }
    if (-not $PythonExe) { $PythonExe = "python" }
}
Write-Log "Python yolu: $PythonExe"

# agy oturum kontrolü
$AgyExe = Join-Path $env:USERPROFILE ".gemini\bin\agy.exe"
if (-not (Test-Path $AgyExe)) {
    $AgyCmd = Get-Command agy -ErrorAction SilentlyContinue
    if ($AgyCmd) {
        $AgyExe = $AgyCmd.Source
    }
}

if (-not $AgyExe -or -not (Test-Path $AgyExe)) {
    Write-Log "[HATA] 'agy' komutu bulunamadı. Antigravity CLI kurulu olduğundan emin olun."
    exit 3
}

& $AgyExe usage *>&1 | Out-Null
if ($LASTEXITCODE -ne 0) {
    Write-Log "[HATA] agy oturum doğrulaması başarısız (exit=$LASTEXITCODE). 'agy login' çalıştırın."
    exit 3
}
Write-Log "agy oturumu doğrulandı."

$PyArgs = @("src\run.py")
if ($Force) { $PyArgs += "--force" }
if ($DryRun) { $PyArgs += "--dry-run" }

& $PythonExe @PyArgs 2>&1 | ForEach-Object {
    $text = $_.ToString()
    Write-Output $text
    Add-Content -Path $LogFile -Value $text -Encoding UTF8
}
$RunExit = $LASTEXITCODE
Write-Log "src/run.py çıkış kodu: $RunExit"

if ($RunExit -ne 0) {
    Write-Log "[UYARI] Çalıştırma sıfır dışı çıkış koduyla bitti ($RunExit). Git push atlandı."
    exit $RunExit
}

if (-not $DryRun -and (Test-Path (Join-Path $RootDir ".git"))) {
    $RemoteUrl = git remote get-url origin 2>$null
    if ($LASTEXITCODE -eq 0 -and $RemoteUrl) {
        git add brain/ modules/
        git diff --cached --quiet
        if ($LASTEXITCODE -ne 0) {
            git commit -m "chore(brain): weekly synthesis $WeekTag"
            if ($LASTEXITCODE -eq 0) {
                git push
                if ($LASTEXITCODE -eq 0) {
                    Write-Log "Git commit & push tamamlandı ($WeekTag)."
                } else {
                    Write-Log "[WARN] git push başarısız oldu."
                }
            }
        } else {
            Write-Log "brain/ ve modules/ içinde commit edilecek değişiklik yok."
        }
    } else {
        Write-Log "Git origin remote tanımlı değil; commit/push atlandı."
    }
}

Write-Log "=== 2. Beyin Haftalık Motor Tamamlandı ==="
exit 0
