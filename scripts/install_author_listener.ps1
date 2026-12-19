<#
.SYNOPSIS
    Moduler 2. Beyin icin yazar istekleri dinleyicisi ve bekcisinin Windows Task Scheduler
    gorevlerini kurar veya kaldirir.
.DESCRIPTION
    Iki gorev tanimlar:
      (a) SecondBrainAuthorListener: oturum acilisinda +1 dk gecikmeyle dogrudan
          `.venv\Scripts\pythonw.exe src\listen_authors.py` calistirir (arada PowerShell yok);
          surekli dinler (zaman limiti sinirsiz, hatada 1 dk arayla 999 kez yeniden baslar).
      (b) SecondBrainAuthorRequests (bekci): oturum acilisinda +2 dk ve her 30 dakikada bir
          `scripts\run_authors.ps1` calistirir; dinleyici calismiyorsa baslatir, kuyruktaki
          bekleyenleri isler (45 dk zaman limiti).
    Kurulumun sonunda dinleyici hemen baslatilir. -Uninstall iki gorevi de kaldirir.
#>

param(
    [switch]$Uninstall,
    [string]$TaskName = "SecondBrainAuthorRequests",
    [string]$ListenerTaskName = "SecondBrainAuthorListener"
)

$ErrorActionPreference = "Stop"

try {
    [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
    $OutputEncoding = [System.Text.Encoding]::UTF8
} catch {}

if ($Uninstall) {
    foreach ($name in @($ListenerTaskName, $TaskName)) {
        $existing = Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue
        if ($existing) {
            Unregister-ScheduledTask -TaskName $name -Confirm:$false
            Write-Output "[OK] Zamanlanmis gorev kaldirildi: $name"
        } else {
            Write-Output "[BILGI] Kaldirilacak gorev bulunamadi: $name"
        }
    }
    exit 0
}

$RootDir = Split-Path -Parent $PSScriptRoot
$GuardianScript = Join-Path $RootDir "scripts\run_authors.ps1"
$PythonWExe = Join-Path $RootDir ".venv\Scripts\pythonw.exe"
$ListenerScript = Join-Path $RootDir "src\listen_authors.py"
if (-not (Test-Path $GuardianScript)) {
    throw "Betik bulunamadi: $GuardianScript"
}
if (-not (Test-Path $PythonWExe)) {
    throw "Python bulunamadi: $PythonWExe"
}
if (-not (Test-Path $ListenerScript)) {
    throw "Betik bulunamadi: $ListenerScript"
}

$CurrentUser = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$Principal = New-ScheduledTaskPrincipal -UserId $CurrentUser -LogonType Interactive -RunLevel Limited

# ---------------------------------------------------------------- (a) Surekli dinleyici
# Dogrudan pythonw.exe: arada powershell.exe acik kalmadigi icin ~76 MB RAM tasarrufu.
$ListenerActionArgs = "src\listen_authors.py"
$ListenerAction = New-ScheduledTaskAction -Execute $PythonWExe -Argument $ListenerActionArgs -WorkingDirectory $RootDir

# Oturum acilisi + 1 dakika gecikme
$ListenerTriggerLogon = New-ScheduledTaskTrigger -AtLogOn -User $CurrentUser
$ListenerTriggerLogon.Delay = "PT1M"

$ListenerSettings = New-ScheduledTaskSettingsSet `
    -StartWhenAvailable `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Seconds 0) `
    -RestartCount 999 `
    -RestartInterval (New-TimeSpan -Minutes 1) `
    -MultipleInstances IgnoreNew `
    -Priority 7

Register-ScheduledTask `
    -TaskName $ListenerTaskName `
    -Action $ListenerAction `
    -Trigger @($ListenerTriggerLogon) `
    -Settings $ListenerSettings `
    -Principal $Principal `
    -Description "Yazar istekleri dinleyicisi: oturum acilisinda (+1 dk) surekli dinler." `
    -Force | Out-Null

Write-Output "[OK] Windows Task Scheduler gorevi kuruldu: $ListenerTaskName"
Write-Output "     Tetikleyici: Oturum acilisi (+1 dk gecikme)"
Write-Output "     Ayarlar    : Sinirsiz sure, RestartCount=999, RestartInterval=1 dk, IgnoreNew, Priority=7"
Write-Output "     Komut      : $PythonWExe $ListenerActionArgs"

# ---------------------------------------------------------------- (b) Bekci
$GuardianActionArgs = "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$GuardianScript`""
$GuardianAction = New-ScheduledTaskAction -Execute "powershell.exe" -Argument $GuardianActionArgs -WorkingDirectory $RootDir

# Oturum acilisi + 2 dakika gecikme
$GuardianTriggerLogon = New-ScheduledTaskTrigger -AtLogOn -User $CurrentUser
$GuardianTriggerLogon.Delay = "PT2M"

# Oturum acikken her 30 dakikada bir; PS 5.1 icin MaxValue yerine 3650 gun
$GuardianTriggerRepeat = New-ScheduledTaskTrigger -Once -At (Get-Date) `
    -RepetitionInterval (New-TimeSpan -Minutes 30) `
    -RepetitionDuration (New-TimeSpan -Days 3650)

$GuardianSettings = New-ScheduledTaskSettingsSet `
    -StartWhenAvailable `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 45) `
    -MultipleInstances IgnoreNew `
    -Priority 7

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $GuardianAction `
    -Trigger @($GuardianTriggerLogon, $GuardianTriggerRepeat) `
    -Settings $GuardianSettings `
    -Principal $Principal `
    -Description "Bekçi: dinleyici çalışmıyorsa başlatır, kuyruktaki bekleyenleri işler" `
    -Force | Out-Null

Write-Output "[OK] Windows Task Scheduler gorevi kuruldu: $TaskName"
Write-Output "     Tetikleyici(1): Oturum acilisi (+2 dk gecikme)"
Write-Output "     Tetikleyici(2): Once + her 30 dakikada bir (3650 gun)"
Write-Output "     Betik         : $GuardianScript"

# ---------------------------------------------------------------- Dinleyiciyi hemen baslat
Write-Output "[BILGI] Dinleyici hemen baslatiliyor: $ListenerTaskName"
Start-ScheduledTask -TaskName $ListenerTaskName
Start-Sleep -Seconds 2

foreach ($name in @($ListenerTaskName, $TaskName)) {
    $registered = Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue
    if ($registered) {
        Write-Output ("     Durum [{0}]: {1} (State={2})" -f $name, $registered.TaskName, $registered.State)
    } else {
        Write-Output ("     Durum [{0}]: gorev durumu okunamadi." -f $name)
    }
}
