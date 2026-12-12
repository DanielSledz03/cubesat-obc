#!/usr/bin/env python3
"""Conservative overlay installer for existing CubeIDE project.
Does not touch .ioc, system clocks, stm32l4xx_it.c/SysTick or existing CAN settings.
Dry run is default. Requires Python 3.10+ and internet for ST FatFs upstream.
"""
from __future__ import annotations
import argparse
import datetime as dt
import re
import shutil
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
# Pinned official ST release compatible with STM32/ffconf.h (FFCONF_DEF 80286).
# Never use /master/: ST updated it to R0.16 (FF_DEFINED 80386).
UPSTREAM = "https://raw.githubusercontent.com/STMicroelectronics/stm32-mw-fatfs/r0.15_stm32cube_20250314/source/"
FATFS_FILES = {"ff.c": "Core/Src/ff.c", "ff.h": "Core/Inc/ff.h",
               "diskio.h": "Core/Inc/diskio.h"}
OWN_FILES = {
    "STM32/obc_sd_bench.c": "Core/Src/obc_sd_bench.c",
    "STM32/obc_sd_bench.h": "Core/Inc/obc_sd_bench.h",
    "STM32/sd_diskio_obc.c": "Core/Src/sd_diskio_obc.c",
    "STM32/ffconf.h": "Core/Inc/ffconf.h",
}
C_SOURCES = ["ff.c", "sd_diskio_obc.c", "obc_sd_bench.c"]


def insert_in_user_section(text: str, label: str, fragment: str) -> str:
    start_marker, end_marker = f"/* USER CODE BEGIN {label} */", f"/* USER CODE END {label} */"
    if text.count(start_marker) != 1 or text.count(end_marker) != 1:
        raise ValueError(f"Brak lub duplikat sekcji USER CODE {label}")
    a = text.index(start_marker) + len(start_marker)
    b = text.index(end_marker, a)
    if fragment.strip() in text[a:b]:
        return text
    return text[:b] + fragment + text[b:]


def patch_main(text: str) -> str:
    orig = text
    text = insert_in_user_section(text, "Includes", '\n#include "obc_sd_bench.h"\n')
    a = text.index("/* USER CODE BEGIN 2 */")
    b = text.index("/* USER CODE END 2 */", a)
    user2 = text[a:b]
    if "OBC_CAN_Init(" not in user2:
        raise ValueError("Nie widze OBC_CAN_Init() w sekcji USER CODE BEGIN 2 main.c")
    if "HAL_SD_DeInit(" in user2 or re.search(r"SD_PWR_EN[^\n]*GPIO_PIN_RESET", user2):
        raise ValueError("W USER CODE 2 karta SD jest wylaczana/deinicjalizowana. "
                         "Wylacz dawny jednorazowy test SD i pozostaw SDMMC zasilone "
                         "w czasie benchmarku.")
    if "MX_SDMMC1_SD_Init();" not in user2:
        text = text[:b] + '''\n  /* SD power-on; initialize SDMMC once. */
  HAL_GPIO_WritePin(SD_PWR_EN_GPIO_Port, SD_PWR_EN_Pin, GPIO_PIN_SET);
  HAL_Delay(100);
  MX_SDMMC1_SD_Init();
''' + text[b:]
    if "OBC_SD_Bench_Init(" not in text:
        a = text.index("/* USER CODE END 2 */")
        text = text[:a] + "\n  OBC_SD_Bench_Init(&hsd1, &hcan1);\n" + text[a:]
    a = text.index("/* USER CODE BEGIN 3 */")
    b = text.index("/* USER CODE END 3 */", a)
    user3 = text[a:b]
    if "OBC_CAN_Process(" not in user3:
        raise ValueError("Nie widze OBC_CAN_Process() w glownej petli USER CODE BEGIN 3")
    if "OBC_SD_Bench_Process(" not in user3:
        text = text[:b] + "\n    OBC_SD_Bench_Process();\n" + text[b:]
    if text == orig:
        print("main.c jest juz zintegrowany")
    return text


def patch_can(text: str) -> str:
    if '"obc_sd_bench.h"' not in text:
        marker = '#include "obc_can.h"'
        if marker not in text:
            raise ValueError("Nie widze #include obc_can.h")
        text = text.replace(marker, marker + '\n#include "obc_sd_bench.h"', 1)
    if "OBC_SD_Bench_OnCanCommand(" not in text:
        marker = 'else if (rxHeader.StdId == OBC_CAN_ID_ACK'
        if marker not in text:
            raise ValueError("Nie znam miejsca w ReceiveMessages() - manualna integracja CAN")
        replacement = '''else if (rxHeader.StdId == OBC_SD_ID_CMD && rxHeader.DLC == 8U)
        {
            OBC_SD_Bench_OnCanCommand(rxData);
        }
        ''' + marker
        text = text.replace(marker, replacement, 1)
    return text


def patch_project(text: str) -> str:
    if "</linkedResources>" not in text:
        raise ValueError("Brak <linkedResources> w pliku .project")
    chunks = []
    for name in C_SOURCES:
        virtual = f"Application/User/Core/{name}"
        if f"<name>{virtual}</name>" not in text:
            chunks.append('''\t\t<link>
\t\t\t<name>%s</name>
\t\t\t<type>1</type>
\t\t\t<locationURI>PARENT-1-PROJECT_LOC/Core/Src/%s</locationURI>
\t\t</link>
''' % (virtual, name))
    if chunks:
        text = text.replace("\t</linkedResources>", "".join(chunks) + "\t</linkedResources>", 1)
    return text


def download_fatfs() -> dict[str, bytes]:
    result: dict[str, bytes] = {}
    for filename in FATFS_FILES:
        url = UPSTREAM + filename
        print("Pobieram", url)
        req = urllib.request.Request(url, headers={"User-Agent": "SilesiaSat1-SD-Bench/1.0"})
        with urllib.request.urlopen(req, timeout=25) as resp:
            result[filename] = resp.read()
    if b"#define FF_DEFINED 80286" not in result["ff.h"] or b"FF_DEFINED != 80286" not in result["ff.c"]:
        raise RuntimeError("Pobrana wersja FatFs nie pasuje do ffconf.h (wymagana R0.15/80286)")
    if len(result["ff.c"]) < 10000 or len(result["diskio.h"]) < 1000:
        raise RuntimeError("Pobrano podejrzanie male pliki FatFs")
    return result


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", default=str(Path.home() / "Desktop/cubesat_soft"))
    ap.add_argument("--apply", action="store_true", help="Dopiero ta opcja dokonuje zmian")
    args = ap.parse_args()
    project = Path(args.project).expanduser().resolve()
    paths = {"main": project / "Core/Src/main.c",
             "can": project / "Core/Src/obc_can.c",
             "eclipse": project / "STM32CubeIDE/.project"}
    for purpose, file in paths.items():
        if not file.is_file():
            raise SystemExit(f"Nie znaleziono {purpose}: {file}")
    # Validate all transformations before changing any files.
    contents = {name: path.read_text(encoding="utf-8") for name, path in paths.items()}
    modified = {"main": patch_main(contents["main"]),
                "can": patch_can(contents["can"]),
                "eclipse": patch_project(contents["eclipse"])}
    print("Projekt:", project)
    for key in paths:
        print(f"  {paths[key].name}: {'zmiany' if modified[key]!=contents[key] else 'bez zmian'}")
    print("Kopiowane pliki:", *(OWN_FILES.values()), sep="\n  ")
    print("FatFs z upstream:", *(FATFS_FILES.values()), sep="\n  ")
    if not args.apply:
        print("\nTo tylko PODGLAD. Uruchom ponownie z --apply, aby wykonac instalacje.")
        return 0
    upstream = download_fatfs()
    backup_dir = project / "BACKUPS_SD_BENCH" / dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    to_write: dict[Path, bytes] = {}
    for key, path in paths.items():
        if modified[key] != contents[key]:
            to_write[path] = modified[key].encode("utf-8")
    for src, dst in OWN_FILES.items():
        to_write[project / dst] = (HERE / src).read_bytes()
    for upstream_name, dst in FATFS_FILES.items():
        to_write[project / dst] = upstream[upstream_name]
    backup_dir.mkdir(parents=True, exist_ok=True)
    for dest, payload in to_write.items():
        if dest.exists():
            saved = backup_dir / dest.relative_to(project)
            saved.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(dest, saved)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(payload)
    print("\nZainstalowano pliki. Kopie zmienionych plikow:", backup_dir)
    print("Teraz: odswiez projekt w CubeIDE (F5), Project > Clean, Build.")
    print("Jesli cos nie dziala, kopie sa w BACKUPS_SD_BENCH.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
