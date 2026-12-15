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

[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8

$RootDir = Split-Path -Parent $PSScriptRoot
$BrainDir = Join-Path $RootDir "brain"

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

$remotes = & $RcloneExe listremotes
if ($remotes -notcontains "gdrive:") {
    Write-Output "Google Drive ('gdrive:') uzak hedefi oluşturuluyor..."
    if ($ClientId -and $ClientSecret) {
        & $RcloneExe config create gdrive drive client_id $ClientId client_secret $ClientSecret
    } else {
        Write-Warning "Özel -ClientId verilmedi. Google ortak istemcide 403 rate_limit_exceeded verirse README'deki kendi Google Cloud Client ID adımlarını kullanın."
        & $RcloneExe config create gdrive drive
    }
    if ($LASTEXITCODE -ne 0) {
        Write-Error "rclone Google Drive yapılandırması başarısız oldu (exit=$LASTEXITCODE)."
        exit $LASTEXITCODE
    }
}

Write-Output "Özet dosyalar Google Drive'a eşitleniyor -> $RemoteTarget"
& $RcloneExe copy $BrainDir $RemoteTarget `
    --include "DASHBOARD.md" `
    --include "*/*- Ana Bilgi.md" `
    --include "*/living-knowledge.md" `
    --include "_cross_synthesis/**" `
    --include "_kavramlar/**"

if ($LASTEXITCODE -ne 0) {
    Write-Error "rclone eşitleme hatası (exit=$LASTEXITCODE)."
    exit $LASTEXITCODE
}

Write-Output "[OK] Google Drive klasörü güncellendi: $RemoteTarget"
exit 0
