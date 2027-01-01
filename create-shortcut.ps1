# Creates a "Laptop Monitor" shortcut that opens the app, with a global hotkey.
# Windows only honours hotkeys of shortcuts on the Desktop or in the Start menu.
param(
    [string]$Folder = [Environment]::GetFolderPath('Desktop'),
    [string]$Hotkey = 'CTRL+ALT+M'
)
$ErrorActionPreference = 'Stop'

$path = Join-Path $Folder 'Laptop Monitor.lnk'
$shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut($path)
$shortcut.TargetPath = Join-Path $PSScriptRoot 'launch.bat'
$shortcut.WorkingDirectory = $PSScriptRoot
$shortcut.WindowStyle = 7  # minimized
$shortcut.Hotkey = $Hotkey
$shortcut.Description = 'CPU, memory, storage, VPN and internet speed'
$shortcut.IconLocation = Join-Path $PSScriptRoot 'icon.ico'
$shortcut.Save()
Write-Host "Created $path"
Write-Host "Double-click it or press $Hotkey to open Laptop Monitor."
