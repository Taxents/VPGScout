# Cuts a VPGScout release: sets Cargo.toml version, commits, tags v<version>, and pushes.
# GitHub Actions then builds VPGScout.exe, VPGScoutSetup.exe, and signed vpgscout.update.
#
# Usage:
#   tools\release.ps1 -Version 3.1.0
#
# Manual offline signing:
#   tools\release.ps1 -Sign path\to\vpgscout.update -Version 3.1.0 -Key path\to\vpgscout.key
#
# One-time signing key setup:
#   1. minisign -G -W -p vpgscout.pub -s vpgscout.key
#      (Keep vpgscout.key offline in a password manager; NEVER commit it.)
#   2. Put the second line of vpgscout.pub (starts with "RW") into PUBLIC_KEY in siege-studio/src/update.rs.
#   3. Add GitHub Actions secret MINISIGN_SECRET_KEY with the full contents of vpgscout.key.
param(
    [Parameter(Mandatory)][string]$Version,
    [string]$Sign,
    [string]$Key
)
$ErrorActionPreference = "Stop"
if ($Version -notmatch '^\d+\.\d+\.\d+$') { throw "version must look like 1.2.3" }

if ($Sign) {
    if (-not $Key) { throw "-Sign needs -Key (the minisign secret key file)" }
    if (-not (Get-Command minisign -ErrorAction SilentlyContinue)) { throw "minisign isn't on PATH" }
    minisign -S -s $Key -m $Sign -x "$Sign.minisig" -t "version:$Version file:vpgscout.update"
    if ($LASTEXITCODE -ne 0) { throw "minisign failed ($LASTEXITCODE)" }
    Write-Host "Wrote $Sign.minisig"
    return
}

$branch = git rev-parse --abbrev-ref HEAD
if ($branch -ne "main") { throw "releases are cut from main (this is $branch)" }
if (git status --porcelain) { throw "commit or stash your changes first" }
git fetch origin main --quiet
if ((git rev-parse HEAD) -ne (git rev-parse origin/main)) { throw "main isn't the same as origin/main; pull or push first" }

$toml = "siege-studio/Cargo.toml"
$lines = (Get-Content $toml) -replace '^version = ".*"', "version = `"$Version`""
[IO.File]::WriteAllLines((Resolve-Path $toml), $lines, [Text.UTF8Encoding]::new($false))
Push-Location siege-studio
try {
    cargo check --quiet
} finally {
    Pop-Location
}
git add $toml siege-studio/Cargo.lock
git commit -m "Release VPGScout $Version"
git tag "v$Version"
git push origin HEAD "v$Version"
Write-Host "Pushed v$Version. Watch the release build at https://github.com/Taxents/VPGScout/actions"
