<#
.SYNOPSIS
    Yazar isteklerini isleyen otonom calistirma betigi (PowerShell 5.1 / 7+ uyumlu).
.DESCRIPTION
    - Proje kokune gecer, Python'u UTF-8 modunda ve BelowNormal oncelikte calistirir.
    - Once api.telegram.org:443 erisimini en cok 3 kez dener; ag yoksa loglayip 0 ile cikar.
    - `src/run_authors.py` calistirip ciktisini `logs/authors_YYYY-MM-DD.log` icine UTF-8 ekler.
    - Python'in cikis kodunu dondurur.
#>

param(
    [switch]$DryRun,
    [string]$Name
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
    Write-Warning "CPU onceligi BelowNormal olarak ayarlanamadi: $_"
}

$LogsDir = Join-Path $RootDir "logs"
if (-not (Test-Path $LogsDir)) {
    New-Item -ItemType Directory -Path $LogsDir -Force | Out-Null
}
$DateTag = Get-Date -Format "yyyy-MM-dd"
$LogFile = Join-Path $LogsDir "authors_$DateTag.log"

function Write-Log {
    param([string]$Message)
    $line = "[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $Message
    Write-Output $line
    Add-Content -Path $LogFile -Value $line -Encoding UTF8
}

Write-Log "=== Yazar Istekleri Motoru Baslatildi (Priority=BelowNormal, DryRun=$DryRun, Name=$Name) ==="

# Ag kontrolu: en cok 3 deneme, 20 sn arayla
$NetworkReady = $false
for ($attempt = 1; $attempt -le 3; $attempt++) {
    $reachable = $false
    try {
        $reachable = Test-NetConnection api.telegram.org -Port 443 -InformationLevel Quiet -WarningAction SilentlyContinue
    } catch {
        $reachable = $false
    }
    if ($reachable) {
        $NetworkReady = $true
        Write-Log "Ag erisimi dogrulandi (deneme $attempt/3)."
        break
    }
    Write-Log "[UYARI] api.telegram.org:443 erisilemedi (deneme $attempt/3)."
    if ($attempt -lt 3) {
        Start-Sleep -Seconds 20
    }
}

if (-not $NetworkReady) {
    Write-Log "[UYARI] Ag erisimi saglanamadi; run_authors.py calistirilmadi."
    exit 0
}

$PythonExe = Join-Path $RootDir ".venv\Scripts\python.exe"
if (-not (Test-Path $PythonExe)) {
    Write-Log "[HATA] Python bulunamadi: $PythonExe"
    exit 2
}

$PyArgs = @("src\run_authors.py")
if ($DryRun) { $PyArgs += "--dry-run" }
if ($Name) { $PyArgs += @("--name", $Name) }

$prevErrPref = $ErrorActionPreference
$ErrorActionPreference = "Continue"
& $PythonExe @PyArgs 2>&1 | ForEach-Object {
    $text = $_.ToString()
    Write-Output $text
    Add-Content -Path $LogFile -Value $text -Encoding UTF8
}
$RunExit = $LASTEXITCODE
$ErrorActionPreference = $prevErrPref
Write-Log "src/run_authors.py cikis kodu: $RunExit"

exit $RunExit
