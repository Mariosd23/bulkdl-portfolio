@echo off
cd /d "%~dp0.."
if not defined BULKDL_HOST set BULKDL_HOST=127.0.0.1
if not defined BULKDL_PORT set BULKDL_PORT=2323
if not defined BULKDL_PYTHON set BULKDL_PYTHON=python
%BULKDL_PYTHON% -m uvicorn dashboard.main:app --host %BULKDL_HOST% --port %BULKDL_PORT% --reload
