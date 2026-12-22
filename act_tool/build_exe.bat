@echo off
rem Builds dist\Margo.exe - one standalone file (needs Python + requirements only on the build machine).
cd /d "%~dp0"
python -m pip install --quiet pyinstaller pillow -r requirements.txt || goto :err
python packaging\make_icon.py packaging\margo.ico || goto :err
python -m PyInstaller --noconfirm --clean --onefile --windowed --name Margo ^
  --icon "%~dp0packaging\margo.ico" --version-file "%~dp0packaging\version_info.txt" ^
  --workpath build --distpath dist --specpath build ^
  --add-data "%~dp0ui;ui" --add-data "%~dp0rules\act_rules.yaml;rules" ^
  --add-data "%~dp0rules\report_rules.yaml;rules" ^
  --add-data "%~dp0lexicons;lexicons" --add-data "%~dp0profiles;profiles" ^
  --add-data "%~dp0packaging\margo.ico;." ^
  --hidden-import win32com.client --hidden-import pythoncom --hidden-import pywintypes ^
  --hidden-import win32cred --hidden-import win32clipboard --hidden-import win32timezone ^
  --collect-submodules rules --hidden-import validate --hidden-import revisions ^
  --hidden-import report_xlsx --hidden-import docx_snapshot --hidden-import PIL.ImageFont --hidden-import regex ^
  --exclude-module pytest --exclude-module tkinter --exclude-module numpy --exclude-module pandas ^
  --exclude-module lxml --exclude-module PIL._avif ^
  "%~dp0act_gui.py" || goto :err
echo.
echo Built: %~dp0dist\Margo.exe
exit /b 0
:err
echo Build failed.
exit /b 1
