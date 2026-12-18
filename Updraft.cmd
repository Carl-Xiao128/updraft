@echo off
rem Start the Updraft tray app with no console window.
start "" "%~dp0.venv\Scripts\pythonw.exe" -P -m updraft
