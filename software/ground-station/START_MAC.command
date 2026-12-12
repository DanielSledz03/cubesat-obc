#!/bin/bash
set -e
cd "$(dirname "$0")"
echo "[SilesiaSat1] Uruchamianie Ground Station..."
python3 -c 'import sys; assert sys.version_info >= (3, 10), "Wymagany Python 3.10+ (python3)."'
if [ ! -d .venv ]; then
  python3 -m venv .venv
fi
source .venv/bin/activate
python -m pip install -q -r requirements.txt
(sleep 2; open 'http://127.0.0.1:8000') &
python -m uvicorn server:app --host 127.0.0.1 --port 8000
