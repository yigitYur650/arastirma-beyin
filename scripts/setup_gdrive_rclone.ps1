<#
.SYNOPSIS
    Google Drive (`gdrive:`) rclone bağlantısını kurar ve 2. Beyin özetlerini eşitler.
.DESCRIPTION
    Not: rclone'un ortak OAuth istemcisi zaman zaman `403 rate_limit_exceeded` verebilir.
    Kendi Google Cloud Desktop OAuth Client ID/Secret değerleriniz varsa `-ClientId` ve `-ClientSecret` ile geçebilirsiniz.
#>

param(
    [string]$ClientId = "",
    [string]$ClientSecret = "",
    [string]$RemoteTarget = "gdrive:NotebookLM/SecondBrain"
)

$ErrorActionPreference = "Stop"

try {
    [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
    $OutputEncoding = [System.Text.Encoding]::UTF8
} catch {}

$RootDir = Split-Path -Parent $PSScriptRoot
$BrainDir = Join-Path $RootDir "brain"
$RemotePrefix = if ($RemoteTarget -match "^([^:]+:)") { $Matches[1] } else { "gdrive:" }
$RemoteAlias = $RemotePrefix.TrimEnd(":")

$RcloneExe = $null
$RcloneCmd = Get-Command rclone -ErrorAction SilentlyContinue
if ($RcloneCmd) {
    $RcloneExe = $RcloneCmd.Source
} else {
    $WinGetLink = Join-Path $env:LOCALAPPDATA "Microsoft\WinGet\Links\rclone.exe"
    if (Test-Path $WinGetLink) {
        $RcloneExe = $WinGetLink
    }
}

if (-not $RcloneExe) {
    Write-Error "rclone.exe bulunamadı. Kurmak için: winget install --id Rclone.Rclone -e"
    exit 1
}

$prevErrPref = $ErrorActionPreference
$ErrorActionPreference = "Continue"
$remotes = & $RcloneExe listremotes 2>$null
$ErrorActionPreference = $prevErrPref

if ($remotes -notcontains $RemotePrefix) {
    Write-Output "Google Drive ('$RemotePrefix') uzak hedefi oluşturuluyor..."
    $ErrorActionPreference = "Continue"
    if ($ClientId -and $ClientSecret) {
        & $RcloneExe config create $RemoteAlias drive client_id $ClientId client_secret $ClientSecret
    } else {
        Write-Warning "Özel -ClientId verilmedi. Google ortak istemcide 403 rate_limit_exceeded verirse README'deki kendi Google Cloud Client ID adımlarını kullanın."
        & $RcloneExe config create $RemoteAlias drive
    }
    $cfgExit = $LASTEXITCODE
    $ErrorActionPreference = $prevErrPref
    if ($cfgExit -ne 0) {
        Write-Error "rclone Google Drive yapılandırması başarısız oldu (exit=$cfgExit)."
        exit $cfgExit
    }
}

Write-Output "Özet dosyalar Google Drive'a eşitleniyor -> $RemoteTarget"
$ErrorActionPreference = "Continue"
& $RcloneExe copy $BrainDir $RemoteTarget `
    --include "DASHBOARD.md" `
    --include "*/*- Ana Bilgi.md" `
    --include "*/living-knowledge.md" `
    --include "_cross_synthesis/**" `
    --include "_kavramlar/**"
$copyExit = $LASTEXITCODE
$ErrorActionPreference = $prevErrPref

if ($copyExit -ne 0) {
    Write-Error "rclone eşitleme hatası (exit=$copyExit)."
    exit $copyExit
}

Write-Output "[OK] Google Drive klasörü güncellendi: $RemoteTarget"
exit 0
