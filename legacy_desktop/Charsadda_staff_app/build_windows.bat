@echo off
REM Builds CharsaddaPoliceStaff.exe (one file, no console). Needs Python 3.10+ from python.org (tick "Add to PATH").
cd /d "%~dp0"
python -m pip install --upgrade pip
python -m pip install pyinstaller openpyxl reportlab
python -m PyInstaller --noconfirm --clean --onefile --windowed --name CharsaddaPoliceStaff --hidden-import openpyxl --collect-submodules reportlab --collect-all arabic_reshaper --collect-submodules bidi --hidden-import PIL.ImageTk --add-data "fonts;fonts" staff_app.py
if exist dist\CharsaddaPoliceStaff.exe (
  echo.
  echo Done: dist\CharsaddaPoliceStaff.exe  - copy it to the Desktop and double-click to run.
) else (
  echo Build failed - see messages above.
)
pause
