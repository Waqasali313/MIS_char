@echo off
REM Runs the app directly with Python (no build needed).
cd /d "%~dp0"
python -c "import openpyxl, reportlab, arabic_reshaper, bidi, PIL.ImageTk" 2>nul || python -m pip install -r requirements.txt
start "" pythonw staff_app.py
