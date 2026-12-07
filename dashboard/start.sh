#!/bin/bash
cd "$(dirname "$0")/.."
: "${BULKDL_HOST:=127.0.0.1}"
: "${BULKDL_PORT:=2323}"
: "${BULKDL_PYTHON:=python3}"
"$BULKDL_PYTHON" -m uvicorn dashboard.main:app --host "$BULKDL_HOST" --port "$BULKDL_PORT" --reload
