<#
.SYNOPSIS
    Modüler 2. Beyin ilk kurulum betiği (her Windows bilgisayarda taşınabilir).
.DESCRIPTION
    - Python 3.11+ kurulumunu otomatik bulur ve `.venv` oluşturur.
    - `requirements.txt` bağımlılıklarını yükler.
    - `.env` yoksa `.env.example` dosyasından kopyalar.
    - `agy usage` ile Antigravity CLI oturumunu kontrol eder.
#>

param(
    [switch]$SkipWizard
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

function Find-SystemPython {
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
            $exe = Join-Path $d.FullName "python.exe"
            if (Test-Path $exe) { $candidates += $exe }
        }
    }
    $pyLauncher = Get-Command py -ErrorAction SilentlyContinue
    if ($pyLauncher) { $candidates += "py" }
    $pyCmd = Get-Command python -ErrorAction SilentlyContinue
    if ($pyCmd -and ($pyCmd.Source -notlike "*WindowsApps*")) { $candidates += $pyCmd.Source }

    foreach ($cand in $candidates) {
        try {
            if ($cand -eq "py") {
                $ver = & py -3 -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')" 2>$null
                if ($LASTEXITCODE -eq 0 -and [version]$ver -ge [version]"3.11") {
                    return @{ Exe = "py"; Prefix = @("-3"); Version = $ver }
                }
            } else {
                $ver = & $cand -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')" 2>$null
                if ($LASTEXITCODE -eq 0 -and [version]$ver -ge [version]"3.11") {
                    return @{ Exe = $cand; Prefix = @(); Version = $ver }
                }
            }
        } catch {}
    }
    return $null
}

Write-Output "=== Modüler 2. Beyin - Kurulum Başlıyor ==="

$VenvPython = Join-Path $RootDir ".venv\Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    $pyInfo = Find-SystemPython
    if (-not $pyInfo) {
        Write-Error "Python 3.11+ bulunamadı. Lütfen https://www.python.org/downloads/ adresinden Python 3.11+ kurun."
        exit 1
    }
    Write-Output "Python bulundu ($($pyInfo.Version)): $($pyInfo.Exe)"
    Write-Output ".venv sanal ortamı oluşturuluyor..."
    $venvArgs = @()
    $venvArgs += $pyInfo.Prefix
    $venvArgs += @("-m", "venv", ".venv")
    $prevErrPref = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    & $pyInfo.Exe @venvArgs
    $venvExit = $LASTEXITCODE
    $ErrorActionPreference = $prevErrPref
    if ($venvExit -ne 0) {
        Write-Error ".venv oluşturulamadı."
        exit 1
    }
} else {
    Write-Output ".venv zaten mevcut: $VenvPython"
}

Write-Output "Python bağımlılıkları yükleniyor (requirements.txt)..."
$prevErrPref = $ErrorActionPreference
$ErrorActionPreference = "Continue"
& $VenvPython -m pip install --upgrade pip -q 2>&1 | Out-Null
& $VenvPython -m pip install -r (Join-Path $RootDir "requirements.txt")
$pipExit = $LASTEXITCODE
$ErrorActionPreference = $prevErrPref
if ($pipExit -ne 0) {
    Write-Error "pip install başarısız oldu."
    exit 1
}

$EnvFile = Join-Path $RootDir ".env"
$EnvExample = Join-Path $RootDir ".env.example"
if (-not (Test-Path $EnvFile) -and (Test-Path $EnvExample)) {
    Copy-Item $EnvExample $EnvFile
    Write-Output "[BİLGİ] .env dosyası .env.example üzerinden oluşturuldu. Telegram için içini doldurun."
}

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

if ($AgyExe) {
    $prevErrPref = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    & $AgyExe usage *>&1 | Out-Null
    $agyExit = $LASTEXITCODE
    $ErrorActionPreference = $prevErrPref
    if ($agyExit -eq 0) {
        Write-Output "[OK] Antigravity CLI (agy) oturumu aktif."
    } else {
        Write-Warning "Antigravity CLI bulundu ancak oturum açık değil. Lütfen 'agy login' çalıştırın."
    }
} else {
    Write-Warning "'agy' CLI bulunamadı. Antigravity CLI kurup 'agy login' yapın."
}

Write-Output ""
Write-Output "=== Kurulum Tamamlandı! Sonraki Adımlar ==="
Write-Output "1. Telegram için .env dosyasını doldurun ve test edin: .\.venv\Scripts\python.exe src\run.py --test-telegram"
Write-Output "2. Modülleri görün / topluluktan kurun: .\.venv\Scripts\python.exe src\manage.py catalog"
Write-Output "3. Hızlı test çalıştırın: .\.venv\Scripts\python.exe src\run.py --dry-run"
Write-Output "4. Pazartesi otomasyonu kurun: powershell -ExecutionPolicy Bypass -File scripts\install_task_scheduler.ps1"

if (-not $SkipWizard) {
    Write-Output ""
    Write-Output "=== Kurulum Sihirbazi ==="
    if (Test-Path (Join-Path $RootDir "src\setup_wizard.py")) {
        & $VenvPython src\setup_wizard.py
        if ($LASTEXITCODE -ne 0) {
            Write-Warning "Kurulum sihirbazi $LASTEXITCODE koduyla bitti."
        }
    } else {
        Write-Warning "Kurulum sihirbazi bulunamadi: src\setup_wizard.py"
    }
}
exit 0
