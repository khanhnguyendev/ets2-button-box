<#
.SYNOPSIS
  Finds ETS2 and copies ets2_buttonbox.dll into bin\win_x64\plugins (overwrites if different).

.EXAMPLE
  .\deploy.ps1              # build if needed, then deploy
  .\deploy.ps1 -WhatIf      # show what would happen, change nothing
  .\deploy.ps1 -Build       # always rebuild before deploying
  .\deploy.ps1 -Remove      # uninstall the plugin DLL
  .\deploy.ps1 -SkipIfRunning  # if ETS2 is running, warn and exit 0 instead of failing
  .\deploy.ps1 -GameDir "E:\steam\steamapps\common\Euro Truck Simulator 2"
#>
[CmdletBinding(SupportsShouldProcess = $true)]
param(
    [string]$GameDir,
    [switch]$Build,
    [switch]$Remove,
    [switch]$SkipIfRunning
)
$ErrorActionPreference = 'Stop'

$AppId   = '227300'                       # ETS2 Steam app id
$DllName = 'ets2_buttonbox.dll'
$Here    = Split-Path -Parent $MyInvocation.MyCommand.Path
$DllSrc  = Join-Path $Here "build\$DllName"

function Test-GameDir([string]$dir) {
    return $dir -and (Test-Path -LiteralPath (Join-Path $dir 'bin\win_x64\eurotrucks2.exe'))
}

function Get-SteamRoots {
    $roots = @()
    foreach ($key in 'HKCU:\Software\Valve\Steam', 'HKLM:\SOFTWARE\WOW6432Node\Valve\Steam', 'HKLM:\SOFTWARE\Valve\Steam') {
        $p = Get-ItemProperty -Path $key -ErrorAction SilentlyContinue
        if ($p) {
            foreach ($name in 'SteamPath', 'InstallPath') {
                $v = $p.$name
                if ($v) { $roots += ($v -replace '/', '\') }
            }
        }
    }
    return $roots | Select-Object -Unique
}

function Get-SteamLibraries {
    $libs = @()
    foreach ($root in Get-SteamRoots) {
        $libs += $root
        $vdf = Join-Path $root 'steamapps\libraryfolders.vdf'
        if (Test-Path -LiteralPath $vdf) {
            foreach ($m in [regex]::Matches((Get-Content -LiteralPath $vdf -Raw), '"path"\s+"([^"]+)"')) {
                $libs += ($m.Groups[1].Value -replace '\\\\', '\')
            }
        }
    }
    return $libs | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -Unique
}

function Find-Game {
    foreach ($lib in Get-SteamLibraries) {
        $manifest = Join-Path $lib "steamapps\appmanifest_$AppId.acf"
        $installDir = 'Euro Truck Simulator 2'
        if (Test-Path -LiteralPath $manifest) {
            $m = [regex]::Match((Get-Content -LiteralPath $manifest -Raw), '"installdir"\s+"([^"]+)"')
            if ($m.Success) { $installDir = $m.Groups[1].Value }
        }
        $dir = Join-Path $lib "steamapps\common\$installDir"
        if (Test-GameDir $dir) { return $dir }
    }
    return $null
}

# --- locate the game
if ($GameDir) {
    if (-not (Test-GameDir $GameDir)) { throw "eurotrucks2.exe not found under '$GameDir\bin\win_x64'." }
} else {
    $GameDir = Find-Game
    if (-not $GameDir) { throw "Could not find ETS2 in any Steam library. Pass -GameDir `"<game folder>`"." }
}
$PluginDir = Join-Path $GameDir 'bin\win_x64\plugins'
$DllDst    = Join-Path $PluginDir $DllName
Write-Host "Game:   $GameDir"
Write-Host "Target: $DllDst"

# --- the DLL is locked while the game runs
$GameRunning = [bool](Get-Process -Name 'eurotrucks2' -ErrorAction SilentlyContinue)

# --- uninstall
if ($Remove) {
    if ($GameRunning) { throw "ETS2 is running. Quit the game first (the plugin DLL is locked while it runs)." }
    if (Test-Path -LiteralPath $DllDst) {
        if ($PSCmdlet.ShouldProcess($DllDst, 'Delete')) {
            Remove-Item -LiteralPath $DllDst -Force
            Write-Host "Removed $DllName."
        }
        $left = @(Get-ChildItem -LiteralPath $PluginDir -Force -ErrorAction SilentlyContinue)
        if ($left.Count -eq 0 -and $PSCmdlet.ShouldProcess($PluginDir, 'Delete empty folder')) {
            Remove-Item -LiteralPath $PluginDir -Force
            Write-Host "Removed empty plugins folder."
        }
    } else {
        Write-Host "Nothing to remove."
    }
    return
}

# --- build when asked, when the DLL is missing, or when any source is newer than it
$NeedBuild = $Build -or -not (Test-Path -LiteralPath $DllSrc)
if (-not $NeedBuild) {
    $dllTime = (Get-Item -LiteralPath $DllSrc).LastWriteTimeUtc
    $sources = @(Get-ChildItem -LiteralPath (Join-Path $Here 'src') -File -Recurse | Where-Object { $_.Extension -in '.cpp', '.h', '.def' }) +
               @(Get-Item -LiteralPath (Join-Path $Here 'build.bat'))
    if ($sources | Where-Object { $_.LastWriteTimeUtc -gt $dllTime }) {
        Write-Host "Plugin sources changed since last build; rebuilding."
        $NeedBuild = $true
    }
}
if ($NeedBuild) {
    if ($PSCmdlet.ShouldProcess($DllSrc, 'Build')) {
        & cmd /c "`"$(Join-Path $Here 'build.bat')`""
        if ($LASTEXITCODE -ne 0) { throw "Build failed." }
    } elseif (-not (Test-Path -LiteralPath $DllSrc)) {
        Write-Host "(DLL not built yet; would build first.)"
    }
}

# --- copy (overwrite only if different)
if ((Test-Path -LiteralPath $DllSrc) -and (Test-Path -LiteralPath $DllDst)) {
    # Hash with .NET directly: Get-FileHash does nothing under -WhatIf.
    $hash = { param($f) $s = [IO.File]::OpenRead($f); try { [BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash($s)) } finally { $s.Dispose() } }
    $same = (& $hash $DllSrc) -eq (& $hash $DllDst)
    if ($same) { Write-Host "Already up to date."; return }
    $action = 'Overwrite'
} else {
    $action = 'Copy'
}
if ($GameRunning) {
    $msg = "ETS2 is running, so the plugin was NOT updated (the DLL is locked). Quit the game and run this again."
    if ($SkipIfRunning) { Write-Warning $msg; return }
    throw $msg
}
if (-not (Test-Path -LiteralPath $PluginDir) -and $PSCmdlet.ShouldProcess($PluginDir, 'Create folder')) {
    New-Item -ItemType Directory -Path $PluginDir | Out-Null
}
if ($PSCmdlet.ShouldProcess($DllDst, $action)) {
    Copy-Item -LiteralPath $DllSrc -Destination $DllDst -Force
    Write-Host "$action done. Start ETS2 and press OK on the 'SDK features' dialog."
}
