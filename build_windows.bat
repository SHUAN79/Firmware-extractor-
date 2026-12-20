@echo off
setlocal enabledelayedexpansion

echo === AS Firmware Extractor (ASFE) Windows Build ===

if not exist ".venv\Scripts\python.exe" (
    echo Creating Python virtual environment...
    py -3.12 -m venv .venv || python -m venv .venv
)

call .venv\Scripts\activate.bat

echo Installing dependencies...
python -m pip install --upgrade pip
pip install -r requirements.txt
pip install -e .

echo Running test suite...
pytest -v
if errorlevel 1 (
    echo ERROR: Tests failed. Aborting packaging.
    exit /b 1
)

echo Packaging ASFE.exe via PyInstaller...
pyinstaller --clean --noconfirm asfe.spec
if errorlevel 1 (
    echo ERROR: PyInstaller build failed.
    exit /b 1
)

echo.
echo Build complete: dist\ASFE.exe
echo Note: Place libusb-1.0.dll in dist\ or drivers\ if not already bundled.
endlocal
