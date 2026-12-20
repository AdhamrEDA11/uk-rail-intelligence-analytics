@echo off
REM Offline install: the two wheels this pipeline needs on Windows.
REM They are in vendor\wheels, so nothing is downloaded.
setlocal
python -m pip install --no-index --find-links "%~dp0vendor\wheels" pyodbc tomli
if errorlevel 1 (
    echo Install failed. Check that Python is on PATH and that vendor\wheels exists.
    exit /b 1
)
echo Done. Next: python -m rail_rebuild preflight
