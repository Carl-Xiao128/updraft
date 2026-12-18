# Stop Updraft from starting when you sign in: removes the Startup shortcut.
$link = Join-Path ([Environment]::GetFolderPath('Startup')) 'Updraft.lnk'
if (Test-Path $link) { Remove-Item $link; Write-Output "OK: removed $link" }
else { Write-Output "Nothing to remove: Updraft was not set to start at sign-in." }
