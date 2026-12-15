<#
.SYNOPSIS
    Modüler 2. Beyin için Windows Task Scheduler görevini kurar veya kaldırır.
.DESCRIPTION
    Her Pazartesi 09:00'da tetiklenir. Bilgisayar o saatte kapalıysa ilk açılışta
    otomatik çalışması için StartWhenAvailable etkinleştirilir.
#>

param(
    [switch]$Uninstall,
    [string]$TaskName = "SecondBrainWeeklyMotor"
)

$ErrorActionPreference = "Stop"

try {
    [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
    $OutputEncoding = [System.Text.Encoding]::UTF8
} catch {}

if ($Uninstall) {
    $existing = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    if ($existing) {
        Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
        Write-Output "[OK] Zamanlanmış görev kaldırıldı: $TaskName"
    } else {
        Write-Output "[BİLGİ] Kaldırılacak görev bulunamadı: $TaskName"
    }
    exit 0
}

$RootDir = Split-Path -Parent $PSScriptRoot
$ScriptPath = Join-Path $RootDir "scripts\run_weekly.ps1"
if (-not (Test-Path $ScriptPath)) {
    throw "Betik bulunamadı: $ScriptPath"
}

$ActionArgs = "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$ScriptPath`""
$Action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument $ActionArgs -WorkingDirectory $RootDir
$Trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday -At 09:00
$Settings = New-ScheduledTaskSettingsSet `
    -StartWhenAvailable `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 30) `
    -Priority 7

$CurrentUser = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$Principal = New-ScheduledTaskPrincipal -UserId $CurrentUser -LogonType Interactive -RunLevel Limited

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $Action `
    -Trigger $Trigger `
    -Settings $Settings `
    -Principal $Principal `
    -Description "Modüler 2. Beyin haftalık araştırma ve sentez motoru (BelowNormal öncelik, StartWhenAvailable)." `
    -Force | Out-Null

Write-Output "[OK] Windows Task Scheduler görevi kuruldu: $TaskName"
Write-Output "     Tetikleyici : Her Pazartesi 09:00 (+ PC kapalıysa ilk açılışta StartWhenAvailable)"
Write-Output "     Betik       : $ScriptPath"
