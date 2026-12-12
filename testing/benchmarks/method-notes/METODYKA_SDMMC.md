# Badanie microSD / SDMMC: metodyka i dokumentacja

## Cel

15-minutowy test funkcjonalny i obciążeniowy podsystemu pamięci OBC: sekwencyjny zapis, odczyt z weryfikacją, wiele małych plików, operacje mieszane i końcowa weryfikacja danych. Wyniki pokazują efektywną przepustowość aplikacji FatFs + HAL + SDMMC + microSD, NIE maksymalną elektryczną przepustowość magistrali ani samej karty.

## Sprzęt

- OBC STM32L452, kontroler SDMMC1, karta microSD zgłaszająca 61 132 800 bloków po 512 B (~29 850 MiB, karta 32 GB).
- Tryb magistrali SDMMC 4-bitowy, przy wyniku końcowym `ClockDiv = 0`, `ClockBypass = DISABLE`, `HardwareFlowControl = ENABLE`. **24 MHz** przy założeniu źródła SDMMC 48 MHz (należy potwierdzić z zegarami aktualnego projektu).
- Zasilanie karty włączane przez `SD_PWR_EN` i opóźnienie stabilizacji, zależnie od integracji aplikacji.
- System plików FatFs R0.15, FAT32 (nie exFAT), wydzielony katalog `0:/SDBENCH`, bez formatowania i nadpisywania poza katalogiem testowym.
- Sterowanie i raportowanie: STM32 → CAN 500 kbit/s → ESP32 USB UART → Python `sd_bench.py`.

## Program, harmonogram, protokół

5 faz po 180 sekund (łącznie 900 s):
1. Zapis sekwencyjny dużego pliku, bloki po 4096 B.
2. Odczyt zapisanych danych i porównanie z deterministycznym wzorcem.
3. Operacje na małych plikach: tworzenie, zapis, odczyt i kasowanie po 512 B, do 128 plików w kolejnych cyklach.
4. Naprzemienny zapis i odczyt przy zmianach offsetu w pliku.
5. Ponowny odczyt i weryfikacja danych.

Duży plik ma limit 64 MiB i jest używany cyklicznie. Łączna suma zarejestrowanych bajtów obejmuje WIELOKROTNY transfer tych samych danych. Synchronizacja pliku podczas sekwencyjnego zapisu po 128 zapisach, w trybie mieszanym po 32 zapisach. Te szczegóły wpływają na wynik i należy je podać, porównując z innymi urządzeniami.

Protokół USB ESP32: `SDSTART,<czas_s>,<run_id>`, `SDSTOP`, `PING`. CAN 0x410 CMD, 0x411 ACK, 0x412 RATE, 0x413 TIMES, 0x414 ERRS. W Pythonie zarejestrowano `SDSTAT` raz na sekundę, stan faz, bajty i czas okna, liczbę operacji, maksymalną latencję, błędy i wiek HEARTBEAT.

## Pomiary i wyliczenia

`throughput_MiB_s = bytes * 1000 / window_ms / 1048576`, gdzie bajty pochodzą z operacji FatFs ukończonych w danym oknie. Rozmiary wynikowe to MiB, nie MB. Średnie po fazach policzono z pominięciem pierwszych dwóch raportów każdej fazy. `max_op_ms` to największe opóźnienie zarejestrowane w danym oknie sekundowym, nie rozkład wszystkich operacji. W v1.2 dla operacji dużych bloków mierzony czas obejmuje przygotowanie / sprawdzanie wzorca (inaczej niż w starszych wersjach).

## Wyniki końcowe — 21.11.2026, pomiar 20261121_155430, run_id=45222

| Faza | Średnia MiB/s | Maks. czas operacji [ms] | Liczba próbek |
|---|---:|---:|---:|
| Zapis sekwencyjny | 0,9004 | 16 | 179 |
| Odczyt i weryfikacja | 0,9213 | 30 | 180 |
| Małe pliki | 0,0400 | 83 | 179 |
| Operacje mieszane | 0,1982 | 45 | 178 |
| Weryfikacja końcowa | 0,9254 | 26 | 181 |

Razem 897 raportów / pomiar 900 s, 563 392 512 B = 537,293 MiB zaewidencjonowanych transferów (odczyty + zapisy; NIE wielkość unikalnie zapisanego zbioru danych). `errors=0`, `verify_errors=0`, `fatfs_result=0` we wszystkich raportach. Największy `heartbeat_age_ms` = 393 ms; to nie jest maksymalny czas transmisji CAN ani odstęp HEARTBEAT.

## Dane z testów krótkich i historia optymalizacji

- Domyślny `ClockDiv=46`, hardware flow disabled: ~0,262 MiB/s zapis, ~0,260 MiB/s odczyt, 60 s bez błędów.
- Zwiększenie zegara do 24 MHz, potem 12 MHz przy wyłączonym flow control: błąd FatFs `FR_DISK_ERR=1` podczas START. Debug HAL `hsd1.ErrorCode=0x20` = RX_OVERRUN, `ClockDiv=2`, hardware flow 0.
- Włączenie `HardwareFlowControl=ENABLE` przy 12 MHz: 60 s bez błędów, ~0,468 / 0,465 MiB/s (próbki logu).
- Przy 24 MHz i flow control: ~0,470 / 0,465 MiB/s (próbki logu). Sam zegar nie był jedynym ograniczeniem.
- Optymalizacja v1.2 obliczania wzorca danych (GCC `-O2` dla trzech funkcji) i rozszerzenie czasu pomiaru: ~0,926 / 0,928 MiB/s w 60 s bez błędów.
- Po pozytywnym krótkim pomiarze: pełne 900 s v1.2; wyniki w tabeli powyżej.

## Źródła firmware i odtwarzanie

- `04_KOD_I_KONFIGURACJA/SDMMC/base_v1_1/` — instalator, FatFs konfiguracja, STM32 `obc_sd_bench.c/.h`, sterownik blokowy, ESP32, Python i README.
- `04_KOD_I_KONFIGURACJA/SDMMC/optymalizacja_v1_2/` — poprawka `obc_sd_bench.c` i patch z opisem.
- Biblioteka FatFs użyta podczas instalacji: tag ST `r0.15_stm32cube_20250314` z repozytorium `STMicroelectronics/stm32-mw-fatfs`. Instalator pierwotnie pobierał `master` (niekompatybilne FatFs R0.16), następnie poprawiono adres do taga R0.15.
- Nie odtwarzać bieżącej konfiguracji przez podmianę `main.c` z wcześniejszego snapshotu projektu: ważne są: funkcja `OBC_SD_Bench_Process()` **wewnątrz** głównej pętli `while(1)`, konfiguracja zegara/flow oraz działący SysTick.
