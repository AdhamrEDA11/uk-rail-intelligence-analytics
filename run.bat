@echo off
REM Same command as ./run.sh, for cmd.exe and PowerShell on Windows.
REM   run.bat                  rebuild against the configured engine (SQL Server)
REM   run.bat --fresh          drop the test database first, then rebuild
REM   run.bat --engine duckdb  run the same SQL on a local DuckDB file
setlocal
cd /d "%~dp0"
python -m rail_rebuild rebuild %*
