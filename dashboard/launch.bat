@echo off
cd /d "%~dp0.."
if not defined BULKDL_HOST set BULKDL_HOST=127.0.0.1
if not defined BULKDL_PORT set BULKDL_PORT=2323
if not defined BULKDL_PYTHON set BULKDL_PYTHON=python
start "BulkDL Server" /min %BULKDL_PYTHON% -m uvicorn dashboard.main:app --host %BULKDL_HOST% --port %BULKDL_PORT% --reload
timeout /t 3 /nobreak >nul
start http://%BULKDL_HOST%:%BULKDL_PORT%
