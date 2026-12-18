# Creates (or refreshes) the "ETS2 Button Box" shortcut on the Desktop, pointing at start.bat.
$ErrorActionPreference = 'Stop'
$here   = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)  # repo root
$target = Join-Path $here 'start.bat'
$lnk    = Join-Path ([Environment]::GetFolderPath('Desktop')) 'ETS2 Button Box.lnk'

# Use the game's icon when the game can be found, else a generic one.
$icon = "$env:SystemRoot\System32\shell32.dll,137"
foreach ($root in (Get-ItemProperty 'HKCU:\Software\Valve\Steam', 'HKLM:\SOFTWARE\WOW6432Node\Valve\Steam' -ErrorAction SilentlyContinue)) {
    foreach ($p in $root.SteamPath, $root.InstallPath) {
        if (-not $p) { continue }
        $vdf = Join-Path ($p -replace '/', '\') 'steamapps\libraryfolders.vdf'
        $libs = @($p -replace '/', '\')
        if (Test-Path -LiteralPath $vdf) {
            $libs += [regex]::Matches((Get-Content -LiteralPath $vdf -Raw), '"path"\s+"([^"]+)"') | ForEach-Object { $_.Groups[1].Value -replace '\\\\', '\' }
        }
        foreach ($lib in $libs) {
            $exe = Join-Path $lib 'steamapps\common\Euro Truck Simulator 2\bin\win_x64\eurotrucks2.exe'
            if (Test-Path -LiteralPath $exe) { $icon = "$exe,0" }
        }
    }
}

$sh = New-Object -ComObject WScript.Shell
$s = $sh.CreateShortcut($lnk)
$s.TargetPath       = $target
$s.WorkingDirectory = $here
$s.IconLocation     = $icon
$s.Description      = 'Deploy the ETS2 Button Box plugin and start the server'
$s.Save()
Write-Host "Shortcut: $lnk"
Write-Host "Icon:     $icon"
