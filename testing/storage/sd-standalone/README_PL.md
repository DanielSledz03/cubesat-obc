# SD_Standalone_Test — STM32L452RCT6

Samodzielny, jednorazowy test microSD utworzony na podstawie `cubesat_soft`.
Oryginalny projekt nie jest używany podczas kompilacji i nie został
zmodyfikowany.

Program inicjalizuje tylko:

- GPIO zasilania karty: `SD_PWR_EN = PA15`, od początku ustawione na HIGH;
- UART3: PB10/PB11, 115200, 8N1;
- SDMMC1: PC8..PC12 i PD2, AF12, identycznie jak w T01–T03;
- zegar HSE 8 MHz i PLL z T01–T03; SYSCLK 48 MHz, SDMMC 48 MHz,
  `ClockDiv=46`, hardware flow control włączony.

CAN, I2C, USART1/kamera, ADC, IMU, EEPROM i logika misji nie są inicjalizowane
ani linkowane do programu. Test nie zawiera ścieżki wyłączającej PA15, nie
wywołuje `HAL_SD_DeInit()` i nie przełącza GPIO SDMMC do trybu analogowego.
Po sukcesie i po błędzie mikrokontroler pozostaje w nieskończonej pętli z
aktywnym zasilaniem karty.

## Przebieg

Po każdym resecie test jest wykonywany dokładnie jeden raz:

1. ustawia PA15 na HIGH i czeka 100 ms;
2. inicjalizuje kartę zawsze początkowo w trybie 1-bit;
3. wariant 4-bit wykonuje `HAL_SD_ConfigWideBusOperation(...4B)`, a wariant
   1-bit pozostaje w trybie 1-bit;
4. odczytuje sektor 0 przez `HAL_SD_ReadBlocks()` bez jego modyfikowania;
5. montuje istniejący system plików przez FatFS — formatowanie jest wyłączone;
6. tworzy/truncuje wyłącznie `0:/SD_TEST.TXT`, zapisuje
   `SilesiaSat1 microSD TEST OK`, wykonuje `f_sync()` i `f_close()`;
7. ponownie otwiera plik tylko do odczytu, sprawdza długość i wszystkie bajty,
   po czym go zamyka.

Bezpośredni zapis surowych sektorów nie jest wykonywany. Funkcja
`HAL_SD_WriteBlocks()` występuje wyłącznie w warstwie `disk_write()` wymaganej
przez FatFS do zapisu pliku i metadanych systemu plików. `f_mkfs()` jest
wyłączone (`FF_USE_MKFS=0`).

## Kompilacja obu wariantów

Wymagany jest GNU Arm Embedded Toolchain (`arm-none-eabi-gcc`).

```sh
cd ~/Desktop/CUBESAT/SD_Standalone_Test
make -j4 all
```

Powstają między innymi:

- `build/4bit/SD_Standalone_Test_4bit.elf` i `.bin`;
- `build/1bit/SD_Standalone_Test_1bit.elf` i `.bin`.

Można też budować warianty osobno: `make 4bit` albo `make 1bit`.

## Wgrywanie przez OpenOCD/ST-Link

Poniższe komendy są przeznaczone dla ST-Link i SWD. Wykonuj je z katalogu
projektu. Wgranie kończy się resetem i uruchomieniem testu.

Wariant 4-bit:

```sh
cd ~/Desktop/CUBESAT/SD_Standalone_Test
openocd -f interface/stlink.cfg -f target/stm32l4x.cfg -c "adapter speed 1000; init; reset halt; program build/4bit/SD_Standalone_Test_4bit.elf verify; reset run; shutdown"
```

Wariant 1-bit:

```sh
cd ~/Desktop/CUBESAT/SD_Standalone_Test
openocd -f interface/stlink.cfg -f target/stm32l4x.cfg -c "adapter speed 1000; init; reset halt; program build/1bit/SD_Standalone_Test_1bit.elf verify; reset run; shutdown"
```

Równoważne skróty: `./tools/flash_4bit.sh` i `./tools/flash_1bit.sh`.

## UART3

Każdy etap wypisuje `OK` albo `FAIL` na UART3, 115200 8N1. Przy błędzie
drukowane są kod szczegółowy i `HAL_SD_ErrorCode`. Ostatni komunikat sukcesu:

```text
[SD] PASS: SD_TEST.TXT verified; SD_PWR_EN remains HIGH
```

## Diagnostyka RAM przez OpenOCD

Globalna, ulotna struktura `sd_test_diag` ma 20 słów `uint32_t` i w obu
zbudowanych obrazach znajduje się pod adresem `0x20000000`. Po uruchomieniu
testu odczekaj chwilę i odczytaj RAM bez resetowania MCU:

```sh
cd ~/Desktop/CUBESAT/SD_Standalone_Test
openocd -f interface/stlink.cfg -f target/stm32l4x.cfg -c "adapter speed 1000; init; halt; mdw 0x20000000 20; resume; shutdown"
```

Nie dodawaj `reset` do komendy odczytu — reset uruchomi test od początku.
Skrypt `./tools/read_diag.sh 4bit` (lub `1bit`) sam pobiera adres symbolu z ELF
i wykonuje ten sam odczyt.

Znaczenie kolejnych słów:

| Offset | Pole | Znaczenie |
|---:|---|---|
| 0 | `magic` | `0x53445453` (`SDTS`) |
| 1 | `version` | `1` |
| 2 | `bus_width` | `4` albo `1` |
| 3 | `stage` | bieżący/ostatni etap, tabela niżej |
| 4 | `result` | `0` trwa, `1` sukces, `0x80000000 \| stage` błąd |
| 5 | `hal_status` | ostatni `HAL_StatusTypeDef` |
| 6 | `hal_sd_error` | `hsd1.ErrorCode` |
| 7 | `fatfs_result` | ostatni `FRESULT`; przed FatFS `0xffffffff` |
| 8 | `bytes_written` | oczekiwane `27` (`0x1b`) |
| 9 | `bytes_read` | oczekiwane `27` (`0x1b`) |
| 10 | `expected_length` | `27` (`0x1b`) |
| 11 | `content_match` | `1` po zgodnej weryfikacji |
| 12 | `sector0_word0` | pierwsze 4 bajty odczytanego sektora 0 |
| 13–17 | dane karty | typ, wersja, klasa, liczba i rozmiar bloków |
| 18 | `run_count` | zawsze `1` w danym uruchomieniu |
| 19 | `sd_power_high` | `1`, jeśli PA15 pozostaje HIGH |

Kody `stage`: 1 boot, 2 power on, 3 wait 100 ms, 4 HAL init, 5 bus width,
6 sector 0 read, 7 mount, 8 create, 9 write, 10 sync, 11 close, 12 reopen,
13 read, 14 verify, 15 final close, 16 pass.

Przykładowy końcowy początek bloku dla wariantu 4-bit to:

```text
0x20000000: 53445453 00000001 00000004 00000010
0x20000010: 00000001 00000000 00000000 00000000
```

czyli poprawny magic/version, magistrala 4-bit, `stage=16` i `result=1`.
