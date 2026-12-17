@echo off
REM Margo 1.0.5 - open the chapter in Word first, then double-click this file.
cd /d "%~dp0"
python -c "import webview, win32com, yaml" 2>nul || pip install pywebview pywin32 pyyaml
start "" pythonw act_gui.py
