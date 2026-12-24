@echo off
rem Sets up Python for Phonidget the first time. The other scripts call this.
cd /d "%~dp0"
if exist ".venv\ready" exit /b 0
if exist ".venv\Scripts\python.exe" goto packages
python -c "import sys; sys.exit(sys.version_info < (3, 10))" 2>nul
if errorlevel 1 (
    echo Phonidget needs Python 3.10 or newer. Install it, then run this again:
    echo     winget install Python.Python.3.12
    exit /b 1
)
echo First start: setting up Python. This takes about a minute.
python -m venv .venv
if errorlevel 1 exit /b 1
:packages
".venv\Scripts\python.exe" -m pip install -q --disable-pip-version-check -r requirements.txt
if errorlevel 1 (
    echo Could not download the Python packages. Check the internet connection, then run this again.
    exit /b 1
)
echo done> ".venv\ready"
exit /b 0
