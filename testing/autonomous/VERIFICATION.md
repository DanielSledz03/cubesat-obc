# Weryfikacja wydania

Wykonano na rzeczywistych źródłach w archiwum, bez połączenia ze stanowiskiem.

| Kontrola | Wynik |
|---|---|
| `python -m unittest discover -s tests_autonomous -q` | 8/8 OK — parser, zapis i rekonstrukcja CSV, restart, wznowienie JPEG i CRC, podsumowanie, analiza; dane wyłącznie w katalogach tymczasowych. |
| `cd cubesat_soft && bash tests/run.sh` | PASS — 1000 cykli, harmonogram, blackout, BENCH i SAFE. |
| `cd cubesat_soft && bash tests/run_camera.sh` | PASS — 300 cykli, czasy uruchomienia, przepełnienie zegara, ponawianie wyłączenia, ACK. |
| `cd cubesat_soft && sh tests/run_autonomous_transfer.sh` | PASS — testowa CRC, wstrzymanie i wznowienie, ACK przed znacznikiem dostarczenia, limit ponowień, zgodność META legacy. |
| `cd 'SilesiaSat1_GroundStation_v3 3' && python -m unittest discover -v` | 10/10 OK. |
| GCC host — kontrola składni zmienionych 6 plików C z oryginalnymi nagłówkami HAL/CMSIS/FatFs | OK, `-Wall -Wextra -Wformat=2 -Werror`, z wyłączeniem ostrzeżeń o konwersji wskaźnik/int wynikających z 64-bitowego hosta. |
| Pełny build STM32 i emulatora | NIE WYKONANO — brak arm-none-eabi-gcc oraz PlatformIO/Xtensa. |
| Flashowanie, rzeczywiste CAN/UART/SD/EEPROM, utrata zasilania i 6 h pracy | NIE WYKONANO — brak stanowiska. |

Polecenie kontroli składni, z katalogu `cubesat_soft` (bash):

```sh
gcc -fsyntax-only -std=gnu11 -Wall -Wextra -Wformat=2 -Werror \
 -Wno-int-to-pointer-cast -Wno-pointer-to-int-cast \
 -DSTM32L452xx -DUSE_HAL_DRIVER \
 -ICore/Inc -IMiddlewares/FatFs -IDrivers/STM32L4xx_HAL_Driver/Inc \
 -IDrivers/STM32L4xx_HAL_Driver/Inc/Legacy \
 -IDrivers/CMSIS/Device/ST/STM32L4xx/Include -IDrivers/CMSIS/Include \
 Core/Src/{obc_app,obc_can,obc_camera,obc_sd,obc_transfer,obc_mission}.c
```

Kompilacja hostowa z atrapami HAL nie jest kompilacją na STM32. Nowy kod bramki wymaga kompilacji PlatformIO i weryfikacji sprzętowej. Weryfikacja jednostkowa nie jest wynikiem pomiarowym do pracy inżynierskiej.

## Porównanie SHA-256 z archiwum wejściowym

Zmieniono 13 istniejących plików źródłowych; 507 zachowanych plików porównano bajtowo jako identyczne. Brak plików źródłowych firmware ESP32-S3 w archiwum. Oryginalny katalog GS pozostaje identyczny. Pominięto cache, środowiska wirtualne, metadane macOS i stare katalogi Debug.

Zmienione:

- `az-delivery 2/src/main.cpp`
- `cubesat_soft/Core/Inc/obc_camera.h`
- `cubesat_soft/Core/Inc/obc_can.h`
- `cubesat_soft/Core/Inc/obc_mission.h`
- `cubesat_soft/Core/Inc/obc_protocol.h`
- `cubesat_soft/Core/Inc/obc_sd.h`
- `cubesat_soft/Core/Inc/obc_transfer.h`
- `cubesat_soft/Core/Src/obc_app.c`
- `cubesat_soft/Core/Src/obc_camera.c`
- `cubesat_soft/Core/Src/obc_can.c`
- `cubesat_soft/Core/Src/obc_mission.c`
- `cubesat_soft/Core/Src/obc_sd.c`
- `cubesat_soft/Core/Src/obc_transfer.c`

Nowe:

- `AUTONOMOUS_TEST.md`
- `VERIFICATION.md`
- `analyze_autonomous_test.py`
- `autonomous_model.py`
- `cubesat_soft/tests/run_autonomous_transfer.sh`
- `cubesat_soft/tests/test_autonomous_transfer.c`
- `requirements-autonomous.txt`
- `run_autonomous_test.py`
- `tests_autonomous/test_autonomous.py`
