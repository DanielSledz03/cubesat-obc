# SilesiaSat1 OBC — firmware STM32L452RCT6 (2026-11-23)

## Zacznij tutaj

To jest **pelny projekt STM32CubeIDE z kodem aplikacyjnym** oparty na starszym archiwum `cubesat_soft.zip` z tej samej rozmowy, zaktualizowanym sterowniku IMU z dostarczonego `User.zip` i schemacie OBC REV A.

**Uwaga o pochodzeniu**: `User.zip` zawiera tylko `obc_imu.c`, `obc_imu.h`, `syscalls.c`, `sysmem.c` oraz startup; NIE zawiera aktualnego `main.c`, `obc_can.c`, `.ioc`, HAL i skonfigurowanego FatFs. Dlatego odtworzono caly projekt ze starszego dostepnego archiwum `cubesat_soft.zip`. To nie jest zrzut aktualnego folderu z Twojego MacBooka. Zachowaj kopie dzialajacego projektu.

### Status funkcji

| Funkcja | Aktualny stan |
|---|---|
| BENCH / AUTONOMOUS / SAFE, automatyczna symulacja 90 s / 20 s | Implementacja w C, testy logiki hosta |
| NTC MCU PC1 / microSD PC2, co 1 s | Zaadaptowane z dzialajacego firmware; wymagaja testu na PCB |
| ASM330LHH: XYZ ACC/GYRO, co 1 s | Zaadaptowane z `User.zip`; wymagaja testu po integracji |
| CAN 500 kbit/s, HELLO/ACK, heartbeat, komendy, status | Zaimplementowane; ramki komend wymagaja nowego firmware ESP32 |
| EEPROM M24256E (32KiB), CRC16, ring 1016 zdarzen | Zaimplementowane; wymagany test I2C/adresu i trwałości zapisu |
| microSD: FAT32, S1LOG.CSV, pliki JPEG, zasilanie PA15 | FatFs aktywny; zdjęcie trafia najpierw do pliku TMP, a po CRC do JPG |
| Fotografowanie przez ESP32-S3, USART1, sterowanie przekaźnikiem CAN | Zgodny protokół T03 `PING/SNAP/PHOTO/DATA/ACK/END`, CRC32 i diagnostyka 0x133 |
| CAN: retransmisja obrazu po powrocie kontaktu | Protokol ACK stop-and-wait; po aktualizacji ESP32, nieprzetestowane z kamerą |
| EPS: prawdziwy pomiar akumulatora, bilans energii | **NIEZAIMPLEMENTOWANE** — tylko zmienna symulacyjna, nie pomiar |
| Pełny transfer pliku S1LOG.CSV do GUI | **NIEZAIMPLEMENTOWANE** (jest odczyt pierścienia zdarzen EEPROM) |
| Zapis historii/stan po fizycznym resecie OBC | EEPROM zdarzeń oraz trwała kolejka zdjęć na microSD (`.JPG` + `.OK`) |

Nie nazywaj tego przetestowanym firmware lotnym: to **demonstrator stanowiskowy**. Tu nie ma lotnych certyfikacji ani weryfikacji przestrzennej.

## Otwarcie w STM32CubeIDE

1. Rozpakuj archiwum ZIP w osobnym folderze (nie nadpisuj aktualnej dzialajacej kopii projektu).
2. W STM32CubeIDE wybierz File → Import → Existing Projects into Workspace.
3. Wskaż katalog `cubesat_soft/STM32CubeIDE` wewnątrz paczki.
4. Clean Project → Build Project (Debug). Po kompilacji wgraj ST-LINK.
5. **Nie generuj teraz ponownie kodu z .ioc**. .ioc pochodzi z wcześniejszego projektu, a runtime przelacza PC1/PC2 przy `NbrOfConversion=1`.

Aktualna wersja została w pełni skompilowana i zlinkowana przez `arm-none-eabi-gcc`; artefakty `.elf`, `.hex` i `.bin` znajdują się w `STM32CubeIDE/Debug`. Test logiki misji na hoście również przechodzi. Nadal wymagany jest test integracyjny na fizycznym OBC, kamerze i karcie.

## microSD — zasilanie i FatFs

Przy starcie `OBC_ENABLE_FATFS` ma wartosc `0`; niczego nie zapisuje na karcie. Jest to bezpieczny stan: w Twoim archiwum nie bylo `ff.c`/`ff.h`, wiec nie dolaczam niezweryfikowanych implementacji systemu plikow ani ryzykownych zapisow surowych sektorow.

Aby **wlaczyc realny zapis na karcie** uruchom na MacBooku (z dostepem do Internetu):

```bash
cd cubesat_soft
bash INSTALL_FATFS.command
```

Skrypt pobierze FatFs R0.15 z `stm32duino/FatFs`, dolaczy zrodlo do projektu CubeIDE, ustawi konfiguracje i wlaczy `OBC_ENABLE_FATFS=1`. **Po tym trzeba zbudowac kod i przetestowac na osobnej karcie FAT32, zrobic kopie danych!** Nie wylaczaj zasilania na pracujacej karcie bez odmontowania. Program w trybie SAFE zamyka pliki, wywoluje deinit SDMMC, ustawia PC8..PC12 i PD2 analogowo (Hi-Z), potem dopiero `SD_PWR_EN=0`.

Gdy FatFs jest wlaczony i zamontowany: `S1LOG.CSV` gromadzi telemetryczne wiersze `T` co sekunde i zdarzenia `E`; zdjecia `P000001.JPG`, `P000002.JPG`, ... zapisane na karcie. JPEG jest przesyłany blokami 512 B z CRC32 bloku i całego obrazu; limit odbiornika wynosi 256 KiB. Niepełny plik `.TMP` jest usuwany, a rozszerzenie `.JPG` otrzymuje dopiero obraz po poprawnej weryfikacji i synchronizacji FatFs.

## Tryby i przykładowy pokaz

- **BENCH** (po restarcie): kontakt przez CAN stale dostepny, NTC/IMU co sekunde, heartbeat co sekunde, HELLO co 3 sekundy; polecenia z GUI.
- **AUTONOMOUS**: cykl 90 s, kontakt 0–20 s, blackout 20–90 s i dokładnie jedno zadanie zdjęcia w 45. sekundzie każdej orbity. Harmonogram włącza się razem z trybem; nie wymaga osobnej komendy operatora. Kamera nadal wymaga gotowej microSD, potwierdzenia przekaźnika i przejścia całej maszyny stanów.
- **SAFE**: brak nowego fotografowania i odczytu IMU, NTC co 5 s, przerwanie aktywnej kamery, flush i odciecie zasilania SD; CAN heartbeat pozostaje dostepny. Automatyczne wejscie w SAFE przy niebezpiecznym NTC (~60C, prog orientacyjny), lub przy *zasymulowanym* `battery_mv<3300` w AUTONOMOUS.

`simulated_battery_mv` **NIE JEST odczytem napiecia akumulatora**; prawdziwe zarzadzanie energia wymaga przyszlego modułu EPS i rzeczywistych pomiarow napiecia/pradu.

## Kamera / dwa rozne ESP32

1. Zewnętrzny **ESP32-WROOM-32 USB+SN65HVD230** odbiera `0x410`, steruje przekaźnikiem GPIO14 i odsyła `0x411`. Pole `actual_state` jest potwierdzeniem zadanego poziomu GPIO, nie pomiarem napięcia. Przy braku ACK lub odmowie (np. kamera nieuzbrojona) STM zgłasza osobny kod błędu.
2. **ESP32-S3 na płytce OBC** komunikuje się przez USART1 115200 8N1: `PING/PONG`, `SNAP`, `PHOTO`, bloki `DATA`/`ACK`, opcjonalne `PERF` i `END`. STM czeka 2 s po załączeniu zasilania oraz ignoruje błędy i tekst startowy UART tylko w tym oknie. CRC32 jest sprawdzane dla każdego bloku i całego JPEG.
3. Po otrzymaniu potwierdzonego obrazu STM zapisuje go na SD i zleca odłączenie zasilania kamery. Powrot kontaktu uruchamia kolejke nadawania zdjec w CAN (stop-and-wait z ACK) do zewnetrznego ESP32, który w kolejnym etapie będzie przekazywal je przez USB do GUI.

## Ważne wskazówki bezpieczeństwa

- **Nie zasilaj OBC jednoczesnie z EPS i zewnetrznego zasilacza**, zgodnie z ostrzezeniem schematu.
- TPS3430 watchdog byl fizycznie rozlaczany w poprzednich testach. Firmware go nie przelacza ani nie zaklada, ze jest aktywny.
- Zmianę trybu na AUTONOMOUS i aktywację fotografowania wykonuj początkowo bez podpietego obciazenia kamery; potem test osobno z zasilaczem lab i ograniczeniem pradu.
- EEPROM: sterownik skanuje adresy `0x50..0x57` (układ ma konfigurowalny adres); trzeba sprawdzic ACK i prawidlowy zapis/odczyt na PCB.
- Ostatnie zmiany `main.c`, jakich nie bylo w `User.zip`, nie mogly zostac odtworzone 1:1. Zachowaj swoje zrodla przed podmiana.

## Weryfikacja

W folderze `tests/` znajduje sie test harmonogramu AUTONOMOUS uruchamiany na komputerze z GCC: `bash tests/run.sh`.

Plik `PROTOKOL_CAN.md` zawiera formaty ramek do napisania firmware zewnętrznego ESP32 i GUI.

**Uwaga kamera:** schemat REV A pokazuje OV2640; aktualnie zamontowany sensor może byc OV5640. Protokol STM32<->ESP32-S3 jest niezalezny od sensora, ale firmware ESP32-S3 musi rozpoznac faktyczny model i wlasciwe zlacze.
