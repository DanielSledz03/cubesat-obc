# Chronologia zmian / awarie / rozwiązania (21.11.2026)

## CAN

1. OBC STM32L452 + CAN1 + TCAN3413 i ESP32 TWAI + SN65HVD230. Najpierw potwierdzano HELLO/ACK, potem HEARTBEAT.
2. Przy długim wysyceniu CAN poprawiono obsługę skrzynek TX (nie zajmować wszystkich trzema ramkami testowymi) i FIFO-priority (nie odwracać kolejności identycznych ramek).
3. CAN Benchmark v1.1: potwierdzenia faz i watchdog komend, obsługa `OBC_COMMAND_TIMEOUT`.
4. CAN Benchmark v1.2: poprawka błędu Pythona przy sprzątaniu po zamknięciu plików (`I/O operation on closed file`).
5. CAN Benchmark v1.3: naprawa fałszywego timeoutu w STM32 (kolejność `ReceiveMessages` i `HAL_GetTick()` / unsigned underflow).
6. 1 Mbit/s 20261121_132122 — pełne 900 s, 21 faz, 903 próbki.
7. 500 kbit/s 20261121_135725 — identyczny plan, przełączone CAN po obu stronach, 903 próbki. W metadanych `plan.json` pozostało stare bitrate 1M, nie edytowano oryginału.

## SDMMC

1. Karta działała już wcześniej; potwierdzono inicjalizację HAL SDMMC1 i rozpoznanie pojemności (29 850 MiB, transfer state=4). W istniejącym drzewie projektu nie było FatFs.
2. Przygotowano instalator FatFs + 5-fazowego benchmarku; pierwotne pobieranie master ST zakończyło się błędem wersji. Przypięto R0.15 tag `r0.15_stm32cube_20250314` — instalacja zakończyła się powodzeniem. Kopia plików na Macu: `~/Desktop/cubesat_soft/BACKUPS_SD_BENCH/20261121_151239` (sam backup na MacBooku, NIE w tym archiwum).
3. Początkowo `SDACK START` nie wracał mimo poprawnego `ACK,0,0` i HEARTBEAT CAN; przyczyną błędnej integracji było umieszczenie `OBC_SD_Bench_Process()` poza `while(1)` w `main.c`. Przeniesiono do pętli; test zaczął działać.
4. 60 s przy `ClockDiv=46`, bez flow control: ok. 0,26 MiB/s.
5. Zmiana `ClockDiv` na 0, potem 2 przy wyłączonym flow control powodowała `FRESULT=1` przy starcie. GDB `hsd1.ErrorCode=0x20` (HAL RX_OVERRUN), `ClockDiv=2`, `HardwareFlowControl=0`.
6. Włączenie `SDMMC_HARDWARE_FLOW_CONTROL_ENABLE`: 60 s przy 12 MHz zakończone poprawnie; 24 MHz również zakończone poprawnie, ale bez wyraźnego wzrostu throughput.
7. Optymalizacja wzorca bajtowego i pomiaru przez `obc_sd_bench.c` v1.2 podniosła próbki sekwencyjnych transferów do ok. 0,93 MiB/s.
8. Zakończono pełny 900 s test przy 24 MHz, 4-bitowym SDMMC, hardware flow włączonym i firmware z poprawką v1.2; nie wykryto błędów FatFs ani niezgodności danych.

## Nie zapominać przy przyszłej integracji

- W `Core/Src/main.c`: `OBC_CAN_Process();` oraz `OBC_SD_Bench_Process();` **wewnątrz** tej samej pętli `while(1)`; nie ma sensu testować starej wersji, w której SD Process stoi poza pętlą.
- Po aktualizacji firmware: STM32CubeIDE Clean/Build, OpenOCD + ST-LINK, flash ELF; skrypt ESP32 CAN bitrate musi zgadzać się z OBC (podczas końcowego SD 500 kbit/s).
- `SysTick_Handler()` powinien inkrementować HAL tick (`HAL_IncTick()`); nie regenerować bezmyślnie `.ioc`, gdyż w historii był problem z przerwaniem.
- W testach SDMMC nie wyciągać microSD, gdy trwa zapis; test nie formatuje, ale tworzy/kasuje testowe pliki w `0:/SDBENCH`.
- Gdyby ponownie pojawił się `FR_DISK_ERR`: GDB `print/x hsd1.ErrorCode`, `print hsd1.Init.ClockDiv`, `print hsd1.Init.HardwareFlowControl`; wcześniej błąd `0x20` był `RX_OVERRUN`.
- Nie utożsamiać 24 MHz zegara SDMMC z throughput uzyskanym z programu. Niektóre pomiary nadal ograniczały obliczenia CPU.
