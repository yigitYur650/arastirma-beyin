<#
.SYNOPSIS
    Moduler 2. Beyin icin yazar istekleri dinleyicisinin Windows Task Scheduler gorevini kurar veya kaldirir.
.DESCRIPTION
    Iki tetikleyici tanimlar:
      (a) Oturum acilisinda, 2 dakika gecikmeyle.
      (b) Oturum acikken her 30 dakikada bir (Once + sinirsiz tekrar).
    StartWhenAvailable, pilde de calisma, 45 dk zaman limiti, MultipleInstances=IgnoreNew, Priority=7.
#>

param(
    [switch]$Uninstall,
    [string]$TaskName = "SecondBrainAuthorRequests"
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
        Write-Output "[OK] Zamanlanmis gorev kaldirildi: $TaskName"
    } else {
        Write-Output "[BILGI] Kaldirilacak gorev bulunamadi: $TaskName"
    }
    exit 0
}

$RootDir = Split-Path -Parent $PSScriptRoot
$ScriptPath = Join-Path $RootDir "scripts\run_authors.ps1"
if (-not (Test-Path $ScriptPath)) {
    throw "Betik bulunamadi: $ScriptPath"
}

$CurrentUser = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name

$ActionArgs = "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$ScriptPath`""
$Action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument $ActionArgs -WorkingDirectory $RootDir

# (a) Oturum acilisi + 2 dakika gecikme
$TriggerLogon = New-ScheduledTaskTrigger -AtLogOn -User $CurrentUser
$TriggerLogon.Delay = "PT2M"

# (b) Oturum acikken her 30 dakikada bir; PS 5.1 icin MaxValue yerine 3650 gun
$TriggerRepeat = New-ScheduledTaskTrigger -Once -At (Get-Date) `
    -RepetitionInterval (New-TimeSpan -Minutes 30) `
    -RepetitionDuration (New-TimeSpan -Days 3650)

$Settings = New-ScheduledTaskSettingsSet `
    -StartWhenAvailable `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 45) `
    -MultipleInstances IgnoreNew `
    -Priority 7

$Principal = New-ScheduledTaskPrincipal -UserId $CurrentUser -LogonType Interactive -RunLevel Limited

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $Action `
    -Trigger @($TriggerLogon, $TriggerRepeat) `
    -Settings $Settings `
    -Principal $Principal `
    -Description "Yazar istekleri dinleyicisi: oturum acilisinda (+2 dk) ve her 30 dakikada bir." `
    -Force | Out-Null

Write-Output "[OK] Windows Task Scheduler gorevi kuruldu: $TaskName"
Write-Output "     Tetikleyici(1): Oturum acilisi (+2 dk gecikme)"
Write-Output "     Tetikleyici(2): Once + her 30 dakikada bir (3650 gun)"
Write-Output "     Betik         : $ScriptPath"

$RegisteredTask = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
if ($RegisteredTask) {
    Write-Output ("     Durum         : {0} (State={1})" -f $RegisteredTask.TaskName, $RegisteredTask.State)
} else {
    Write-Output "     Durum         : Gorev durumu okunamadi."
}
