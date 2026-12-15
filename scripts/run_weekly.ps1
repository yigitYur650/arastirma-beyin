<#
.SYNOPSIS
    Modüler 2. Beyin haftalık otonom çalıştırma betiği (PowerShell 5.1 / 7+ uyumlu).
.DESCRIPTION
    - Haftalık kilidi (`state/last_run_week.txt`) kontrol eder.
    - Süreç CPU önceliğini `BelowNormal` yapar.
    - `agy usage` ile Antigravity CLI oturumunu doğrular.
    - `src/run.py` çalıştırıp çıktıyı `logs/run_YYYY-Www.log` içine UTF-8 kaydeder.
    - Başarılı olursa (`exit 0`) ve kullanıcıya ait bir git remote varsa `brain/` ve `modules/` değişikliklerini commit & push eder.
#>

param(
    [switch]$Force,
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"

try {
    [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
    $OutputEncoding = [System.Text.Encoding]::UTF8
} catch {}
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

# Python isocalendar() ile birebir uyumlu ISO-8601 hafta hesaplama (Perşembe kuralı)
$now = Get-Date
$dayOffset = 3 - (([int]$now.DayOfWeek + 6) % 7)
$thursday = $now.AddDays($dayOffset)
$isoYear = $thursday.Year
$jan4 = Get-Date -Year $isoYear -Month 1 -Day 4
$week1Monday = $jan4.AddDays(-(([int]$jan4.DayOfWeek + 6) % 7))
$isoWeekNum = [int][Math]::Floor(($thursday - $week1Monday).TotalDays / 7) + 1
$WeekTag = "{0}-W{1:D2}" -f $isoYear, $isoWeekNum

$LockFile = Join-Path $RootDir "state\last_run_week.txt"
if (-not $Force -and -not $DryRun -and (Test-Path $LockFile)) {
    $rawLock = Get-Content -Path $LockFile -Encoding UTF8 -Raw -ErrorAction SilentlyContinue
    $LastWeek = if ($null -ne $rawLock) { $rawLock.Trim() } else { "" }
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

# Python yolunu dinamik bul (.venv öncelikli, >= 3.11)
$PythonExe = Join-Path $RootDir ".venv\Scripts\python.exe"
$PythonPrefix = @()
if (-not (Test-Path $PythonExe)) {
    $PythonExe = $null
    $candidates = @()
    $localPyDir = Join-Path $env:LOCALAPPDATA "Programs\Python"
    if (Test-Path $localPyDir) {
        $dirs = Get-ChildItem -Path $localPyDir -Directory -Filter "Python3*" | Sort-Object {
            $verNum = $_.Name -replace '[^0-9]', ''
            if ($verNum.Length -ge 2) {
                [int]$verNum.Substring(0, 1) * 100 + [int]$verNum.Substring(1)
            } else { 0 }
        } -Descending
        foreach ($d in $dirs) {
            $cand = Join-Path $d.FullName "python.exe"
            if (Test-Path $cand) { $candidates += $cand }
        }
    }
    $pyLauncher = Get-Command py -ErrorAction SilentlyContinue
    if ($pyLauncher) { $candidates += "py" }
    $pyCmd = Get-Command python -ErrorAction SilentlyContinue
    if ($pyCmd -and ($pyCmd.Source -notlike "*WindowsApps*")) { $candidates += $pyCmd.Source }

    foreach ($cand in $candidates) {
        try {
            $ver = if ($cand -eq "py") {
                & py -3 -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')" 2>$null
            } else {
                & $cand -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')" 2>$null
            }
            if ($LASTEXITCODE -eq 0 -and [version]$ver -ge [version]"3.11") {
                $PythonExe = $cand
                if ($cand -eq "py") { $PythonPrefix = @("-3") }
                break
            }
        } catch {}
    }
    if (-not $PythonExe) { $PythonExe = "python" }
}
Write-Log "Python yolu: $PythonExe"

# agy oturum kontrolü
$agyCandidates = @(
    (Join-Path $env:USERPROFILE ".gemini\bin\agy.exe"),
    (Join-Path $env:USERPROFILE ".gemini\bin\agy.cmd"),
    (Join-Path $env:USERPROFILE ".gemini\antigravity\bin\agy.exe"),
    (Join-Path $env:LOCALAPPDATA "Programs\Antigravity\bin\agy.exe"),
    (Join-Path $env:LOCALAPPDATA "Programs\Antigravity\bin\agy.cmd")
)
$AgyExe = $agyCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $AgyExe) {
    $AgyCmd = Get-Command agy -ErrorAction SilentlyContinue
    if ($AgyCmd) { $AgyExe = $AgyCmd.Source }
}

if (-not $AgyExe) {
    Write-Log "[HATA] 'agy' komutu bulunamadı. Antigravity CLI kurulu olduğundan emin olun."
    exit 3
}

$prevErrPref = $ErrorActionPreference
$ErrorActionPreference = "Continue"
& $AgyExe usage *>&1 | Out-Null
$agyExit = $LASTEXITCODE
$ErrorActionPreference = $prevErrPref

if ($agyExit -ne 0) {
    Write-Log "[HATA] agy oturum doğrulaması başarısız (exit=$agyExit). 'agy login' çalıştırın."
    exit 3
}
Write-Log "agy oturumu doğrulandı."

$PyArgs = @()
$PyArgs += $PythonPrefix
$PyArgs += @("src\run.py")
if ($Force) { $PyArgs += "--force" }
if ($DryRun) { $PyArgs += "--dry-run" }

$ErrorActionPreference = "Continue"
& $PythonExe @PyArgs 2>&1 | ForEach-Object {
    $text = $_.ToString()
    Write-Output $text
    Add-Content -Path $LogFile -Value $text -Encoding UTF8
}
$RunExit = $LASTEXITCODE
$ErrorActionPreference = $prevErrPref
Write-Log "src/run.py çıkış kodu: $RunExit"

if ($RunExit -ne 0) {
    Write-Log "[UYARI] Çalıştırma sıfır dışı çıkış koduyla bitti ($RunExit). Git push atlandı."
    exit $RunExit
}

$GitCmd = Get-Command git -ErrorAction SilentlyContinue
if (-not $DryRun -and $GitCmd -and (Test-Path (Join-Path $RootDir ".git"))) {
    $ErrorActionPreference = "Continue"
    $RemoteUrl = (git remote get-url origin 2>$null)
    $remoteExit = $LASTEXITCODE
    if ($remoteExit -eq 0 -and $RemoteUrl) {
        if ($RemoteUrl -match "yigitYur650/arastirma-beyin") {
            Write-Log "Origin şablon reposuna işaret ediyor; otomatik commit/push atlandı (kendi reponuza bağlayın)."
        } else {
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
        }
    } else {
        Write-Log "Git origin remote tanımlı değil; commit/push atlandı."
    }
    $ErrorActionPreference = $prevErrPref
}

Write-Log "=== 2. Beyin Haftalık Motor Tamamlandı ==="
exit 0
