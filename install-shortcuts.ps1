# Puts Phonidget in the Start menu and starts it with Windows. Run with -Remove to undo.
param([switch]$Remove)
$pc = Join-Path $PSScriptRoot 'pc'
if (-not $Remove) {
    & (Join-Path $pc 'prepare.cmd')
    if ($LASTEXITCODE) { exit 1 }
}
foreach ($folder in 'Startup', 'Programs') {
    $path = Join-Path ([Environment]::GetFolderPath($folder)) 'Phonidget.lnk'
    if ($Remove) {
        if (Test-Path $path) { Remove-Item $path; "Removed $path" }
        continue
    }
    $link = (New-Object -ComObject WScript.Shell).CreateShortcut($path)
    $link.TargetPath = Join-Path $pc '.venv\Scripts\pythonw.exe'
    $link.Arguments = 'tray.py'
    $link.WorkingDirectory = $pc
    $link.IconLocation = (Join-Path $pc 'phonidget.ico') + ',0'
    $link.Description = 'Phonidget: phone panel, mic and webcam'
    $link.Save()
    "Created $path"
}
