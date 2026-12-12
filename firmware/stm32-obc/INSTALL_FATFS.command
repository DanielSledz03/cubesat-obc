#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
URL='https://raw.githubusercontent.com/stm32duino/FatFs/main/src'
mkdir -p Middlewares/FatFs
for f in ff.c ff.h diskio.h; do
  echo "Downloading FatFs $f..."
  curl --fail --location --retry 3 "$URL/$f" -o "Middlewares/FatFs/$f"
done
python3 tools/enable_fatfs.py
echo 'OK: FatFs source added. Reopen project in CubeIDE, Clean and Build.'
echo 'Use a separate FAT32 test card; back up its content before hardware testing.'
