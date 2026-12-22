@echo off
REM Margo 1.3.0 - open the chapter in Word first, then double-click this file.
cd /d "%~dp0"
python -c "import webview, win32com, yaml, regex" 2>nul || pip install pywebview pywin32 pyyaml regex
start "" pythonw act_gui.py
