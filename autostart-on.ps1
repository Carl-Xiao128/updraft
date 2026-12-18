# Start Updraft when you sign in to Windows: puts a shortcut in your Startup folder.
# Undo with autostart-off.ps1.
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$startup = [Environment]::GetFolderPath('Startup')
$link = Join-Path $startup 'Updraft.lnk'
$shell = New-Object -ComObject WScript.Shell
$s = $shell.CreateShortcut($link)
$s.TargetPath = Join-Path $here '.venv\Scripts\pythonw.exe'
$s.Arguments = '-m updraft'
$s.WorkingDirectory = $here
$s.Description = 'Updraft voice and screen agent'
$s.Save()
if (Test-Path $link) { Write-Output "OK: Updraft will start at sign-in. Shortcut: $link" }
else { Write-Output "FAILED: the shortcut was not created." }
