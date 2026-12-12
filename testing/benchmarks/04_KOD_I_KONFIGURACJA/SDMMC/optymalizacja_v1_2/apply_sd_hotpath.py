#!/usr/bin/env python3
"""Install only optimized STM32 SD bench module. No CAN, HAL, .ioc or clock changes.
Dry run is default. --apply creates a timestamped backup and writes one C file.
"""
from pathlib import Path
import argparse, hashlib, sys, datetime

p=argparse.ArgumentParser()
p.add_argument('--project', default='~/Desktop/cubesat_soft')
p.add_argument('--apply', action='store_true')
args=p.parse_args()
source=Path(__file__).with_name('obc_sd_bench.c')
target=Path(args.project).expanduser()/'Core/Src/obc_sd_bench.c'
if not target.is_file(): sys.exit(f'Brak pliku: {target}')
a=target.read_text()
b=source.read_text()
# Inspect current code, avoid overwriting unknown hand edits.
expected=(
    'static uint8_t pattern(uint32_t offset)',
    'static void fill(uint32_t at, uint32_t count)',
    'static uint32_t mismatch(uint32_t at, uint32_t count)',
    '#define CHUNK        4096U',
    'static void do_write(void)',
    'static void do_read(uint8_t verify)',
)
if 'SD_BENCH_FAST' in a:
    print('Wyglada na to, ze optymalizacja jest juz zainstalowana. Nie zmieniono pliku.')
    sys.exit(0)
if not all(marker in a for marker in expected):
    sys.exit('Projekt zawiera inna wersje obc_sd_bench.c. Niczego nie zmieniono; potrzeba recznego diff.')
# Strict SHA check: the deployed file must match the official v1.1 bundle,
# including any added newlines. This prevents clobbering user modifications.
EXPECTED_SHA256 = '2cce59014c1f27699790d14c379584d77a972583c987d6f6b7478bfcf88d7326'
sha=hashlib.sha256(target.read_bytes()).hexdigest()
if sha != EXPECTED_SHA256:
    sys.exit(f'Plik rozni sie od wersji v1.1 (SHA256={sha}). Niczego nie zmieniono. Przeslij ten plik do dopasowania.')
print('Cel:', target)
print('Zmiana: 3 funkcje wzorca danych zoptymalizowane (-O2), poprawiony pomiar czasu operacji.')
if not args.apply:
    print('PODGLAD. Aby zastosowac, uruchom ponownie z --apply.')
    sys.exit(0)
backup_dir=Path(args.project).expanduser()/'BACKUPS_SD_BENCH'/datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
backup_dir.mkdir(parents=True,exist_ok=False)
backup=backup_dir/'obc_sd_bench.c'
backup.write_bytes(target.read_bytes())
target.write_bytes(source.read_bytes())
print('Zapisano. Kopia starego pliku:',backup)
print('W STM32CubeIDE: F5, Build. Wgraj nowy ELF i wykonaj --quick.')
