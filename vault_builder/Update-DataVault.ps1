# Update-DataVault.ps1
# Downloads the latest Lockd "Data Vault" notes from GitHub and puts them inside your
# Obsidian vault. Your own notes are never touched: only the "Data Vault" folder is replaced,
# and the old copy is saved first in %LOCALAPPDATA%\LockdDataVault\backup.
#
# Run by hand:  powershell -ExecutionPolicy Bypass -File .\Update-DataVault.ps1
# Optional:     -VaultPath "C:\path\to\Lockd Notes"   (otherwise it finds the vault named "Lockd Notes")
#               -Force                                (update even if nothing changed)

param(
    [string]$VaultPath = "",
    [string]$VaultName = "Lockd Notes",
    [switch]$Force
)

$ErrorActionPreference = "Stop"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$Base    = "https://raw.githubusercontent.com/LockdPicks/lockd-data/vault"
$AppDir   = Join-Path $env:LOCALAPPDATA "LockdDataVault"
$LogFile = Join-Path $AppDir "update.log"
New-Item -ItemType Directory -Force -Path $AppDir | Out-Null

function Log($msg) {
    $line = "{0}  {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm"), $msg
    Write-Host $line
    Add-Content -Path $LogFile -Value $line
}

try {
    # 1. Find the Obsidian vault
    if (-not $VaultPath) {
        $cfg = Join-Path $env:APPDATA "obsidian\obsidian.json"
        if (Test-Path $cfg) {
            $vaults = (Get-Content $cfg -Raw | ConvertFrom-Json).vaults
            foreach ($p in $vaults.PSObject.Properties) {
                if ((Split-Path $p.Value.path -Leaf) -eq $VaultName) { $VaultPath = $p.Value.path; break }
            }
        }
    }
    if (-not $VaultPath -or -not (Test-Path $VaultPath)) {
        throw "Couldn't find the Obsidian vault '$VaultName'. Run again with -VaultPath ""C:\path\to\$VaultName""."
    }
    Log "Vault: $VaultPath"

    # 2. Skip if this build is already installed
    $remoteVersion = (Invoke-WebRequest "$Base/version.txt" -UseBasicParsing).Content.Trim()
    $versionFile = Join-Path $AppDir "version.txt"
    $target = Join-Path $VaultPath "Data Vault"
    if (-not $Force -and (Test-Path $versionFile) -and (Test-Path $target)) {
        if ((Get-Content $versionFile -Raw).Trim() -eq $remoteVersion) {
            Log "Already up to date ($remoteVersion)."
            exit 0
        }
    }

    # 3. Download and unzip to a temp folder
    $tmp = Join-Path $env:TEMP ("lockd-vault-" + [guid]::NewGuid().ToString("N"))
    New-Item -ItemType Directory -Path $tmp | Out-Null
    $zip = Join-Path $tmp "data-vault.zip"
    Invoke-WebRequest "$Base/data-vault.zip" -OutFile $zip -UseBasicParsing
    Expand-Archive -Path $zip -DestinationPath $tmp -Force
    $new = Join-Path $tmp "Data Vault"
    if (-not (Test-Path (Join-Path $new "Data Home.md"))) { throw "The download looks wrong (no Data Home note). Nothing was changed." }

    # 4. Back up the current Data Vault, then swap in the new one
    if (Test-Path $target) {
        $backup = Join-Path $AppDir "backup"
        if (Test-Path $backup) { Remove-Item $backup -Recurse -Force }
        New-Item -ItemType Directory -Path $backup | Out-Null
        Copy-Item $target -Destination $backup -Recurse -Force
        Remove-Item $target -Recurse -Force
    }
    Copy-Item $new -Destination $VaultPath -Recurse -Force
    Remove-Item $tmp -Recurse -Force

    Set-Content -Path $versionFile -Value $remoteVersion
    Log "Updated Data Vault: $remoteVersion"
}
catch {
    Log "ERROR: $($_.Exception.Message)"
    exit 1
}
