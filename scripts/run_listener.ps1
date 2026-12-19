<#
.SYNOPSIS
    Yazar isteklerini surekli dinleyen arka plan surecini baslatir (PowerShell 5.1 / 7+ uyumlu).
.DESCRIPTION
    - Proje kokune gecer, Python'u UTF-8 modunda ve BelowNormal oncelikte calistirir.
    - `.venv\Scripts\pythonw.exe src\listen_authors.py` surecini pencere acmadan baslatir.
    - Surec bitene kadar bekler (zamanlanmis gorev "Calisiyor" gorunur) ve cikis kodunu dondurur.
#>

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

function Write-Log {
    param([string]$Message)
    $line = "[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $Message
    try { Write-Output $line } catch {}
    try {
        $DateTag = Get-Date -Format "yyyy-MM-dd"
        $LogFile = Join-Path $LogsDir "listener_runner_$DateTag.log"
        Add-Content -Path $LogFile -Value $line -Encoding UTF8
    } catch {}
}

$PythonExe = Join-Path $RootDir ".venv\Scripts\pythonw.exe"
if (-not (Test-Path $PythonExe)) {
    Write-Log "[HATA] pythonw.exe bulunamadi: $PythonExe"
    exit 2
}

$ListenerScript = Join-Path $RootDir "src\listen_authors.py"
if (-not (Test-Path $ListenerScript)) {
    Write-Log "[HATA] Betik bulunamadi: $ListenerScript"
    exit 2
}

Write-Log "Dinleyici baslatiliyor (Priority=BelowNormal): $PythonExe src\listen_authors.py"

$proc = $null
try {
    $proc = Start-Process -FilePath $PythonExe -ArgumentList @("src\listen_authors.py") -WorkingDirectory $RootDir -NoNewWindow -PassThru
    try {
        $proc.PriorityClass = [System.Diagnostics.ProcessPriorityClass]::BelowNormal
    } catch {}
    $proc.WaitForExit()
    $RunExit = $proc.ExitCode
} catch {
    Write-Log "[HATA] Dinleyici baslatilamadi: $($_.Exception.Message)"
    exit 1
}

Write-Log "Dinleyici sureci durdu; cikis kodu: $RunExit"
exit $RunExit
