# SilesiaSat1 CAN Benchmark v1.3 — naprawa falszywego timeoutu w STM32

**Zmiana wzgledem v1.2: TYLKO STM32/obc_can.c.**

Problem: `OBC_CAN_Process` pobieral `now=HAL_GetTick()` przed `ReceiveMessages()`,
a przychodzaca w trakcie komenda mogla zaktualizowac `benchLastCommandMs`
o 1 ms pozniej. Odejmowanie `uint32_t` dawalo wtedy olbrzymia liczbe
i watchdog falszywie wykrywal utrate sterowania.

Rozwiazanie: `ReceiveMessages();` jest teraz PRZED `uint32_t now = HAL_GetTick();`.

**Instrukcje:**
1. Podmien `~/Desktop/cubesat_soft/Core/Src/obc_can.c` na `STM32/obc_can.c` z tej paczki.
2. W STM32CubeIDE wykonaj Build, nastepnie wgraj nowy plik ELF przez OpenOCD.
3. Nie zmieniaj `obc_can.h`, `main.c`, `.ioc`, ESP32 ani Pythona, jesli juz sa w wersji v1.2.
4. Uruchom `--quick`, nastepnie 15-minutowy benchmark.

Pozostale instrukcje v1.2 zamieszczone ponizej.

---

# SilesiaSat1 CAN Benchmark v1.2 — poprawka zamykania testu

**Zmiany względem v1.1:**
- Usunieto blad `I/O operation on closed file` po udanym tescie.
- Przed awaryjnym/koncowym poleceniem STOP Python odlacza callbacki zapisujace do `samples.csv` i `events.txt`, gdyz pliki mogly juz zostac zamkniete.
- Nie trzeba ponownie wgrywac STM32 ani ESP32, jezeli firmware v1.1 dziala — zmienil sie tylko `Python/can_bench.py`.
- Poprzedni test `--quick` zakonczyl wszystkie 5 faz; komunikat o zamknietym pliku dotyczyl sprzatania po tescie, nie bledow transmisji CAN.

---

## Zmiany v1.1


**Zmiany względem v1.0:**
- STM32 odróżnia automatyczny timeout polecenia (marker 0xAD) od zwykłego ACK (0xAC).
- ESP32 generuje `EVENT,OBC_COMMAND_TIMEOUT` i `EVENT,PHASE_CHANGE,...`.
- Python wypisuje rzeczywistą fazę ESP32 (nie tylko fazę planowaną), liczbę HEARTBEAT i wiek ostatniego potwierdzenia CAN.
- Python ponawia SET co 1 s, ostrzega po 4 s braku ACK i zatrzymuje test po 8 s lub po wykryciu watchdog timeoutu.
- `events.txt` zapisuje także powtarzane potwierdzenia `CAN_ACK,...`.

**Ważne:** trzeba podmienić wszystkie 3 składniki: `STM32/obc_can.c`, szkic ESP32 oraz `Python/can_bench.py`. Sam Python v1.1 ze starym firmware nie rozpozna znacznika timeoutu, choć nadal pokaże brak ACK.

Wykonaj na początek `--quick`. Jeśli test się nie powiedzie, sprawdź `events.txt` (potwierdzenia) oraz log `faza ESP=...`.

# SilesiaSat1 — eksperyment wydajności magistrali CAN (15 minut)

## Cel

Powtarzalny pomiar obciążenia klasycznej magistrali CAN 1 Mbit/s pomiędzy:
- OBC: STM32L452 (bxCAN) + TCAN3413;
- stacja testowa: ESP32-WROOM-32 (TWAI) + SN65HVD230 (KAmod CAN);
- komputer nadzorujący: macOS, Python przez USB UART do ESP32.

**Python faktycznie steruje liczbą generowanych ramek na STM32**. USB -> ESP32 -> CAN ID 0x400 -> STM32. OBC potwierdza każdą zmianę fazy ramką 0x401, ESP32 przesyła potwierdzenie po USB do Pythona. Wszystkie fazy realizują się automatycznie bez przeprogramowywania mikrokontrolerów.

## Przygotowanie sprzętu

- W STM32 `MX_CAN1_Init()` pozostaw **1 Mbit/s**, preskaler 3, BS1=13 TQ, BS2=2 TQ (przy zegarze CAN 48 MHz).
- **Ważne:** `hcan1.Init.TransmitFifoPriority = ENABLE;` w `MX_CAN1_Init()` — gwarantuje kolejność zgłoszeń nadawczych przy identycznym ID 0x500. Inaczej `Order` może rosnąć bez resetu OBC.
- AutoRetransmission najlepiej `ENABLE`, zanotuj ustawienie w metodyce.
- W projekcie utrzymaj działającą obsługę `SysTick_Handler()` i `HAL_IncTick()`. Nie trzeba regenerować `.ioc`.
- ESP32 CAN TX GPIO17, CAN RX GPIO16, TWAI 1 Mbit/s. Kamera przekaźnik GPIO14 = HIGH (wyłączona). OBC przekaźnik GPIO27 = LOW (włączony).
- Transceivery: CAN_H↔CAN_H, CAN_L↔CAN_L, wspólna GND. Terminuje się obydwa fizyczne końce magistrali 120 Ω. Przy **wyłączonym** zasilaniu i poprawnej terminacji rezystancja między CAN_H i CAN_L powinna wynosić około 60 Ω.
- Na czas eksperymentu nie podłączaj innych sterowanych urządzeń do tej magistrali. Użyj stabilnego zasilania i nie zmieniaj przewodów podczas pomiarów.

## Pliki

- `STM32/obc_can.c`, `STM32/obc_can.h` — kompletna wersja modułu dla `Core/Src` i `Core/Inc`.
- `ESP32/SilesiaSat_CAN_Benchmark.ino` — kompletny szkic dla ESP32 (Arduino).
- `Python/can_bench.py` — automatyczny harmonogram, rejestracja CSV, wykresy.
- `Python/requirements.txt` — pakiety Python.

### 1. STM32 — podmiana modułu CAN

**Zrób kopię obecnych plików** przed podmianą. Skopiuj `STM32/obc_can.c` do:

`~/Desktop/cubesat_soft/Core/Src/obc_can.c`

oraz `STM32/obc_can.h` do:

`~/Desktop/cubesat_soft/Core/Inc/obc_can.h`

To są Twoje już podpięte do STM32CubeIDE pliki. **Nie twórz kolejnych kopii w `STM32CubeIDE/Application/User/Core/`**, jeśli wcześniej dodałeś je jako linked files.

Pozostaw `main.c` bez zmian, o ile ma już:

```c
#include "obc_can.h"
```

po `MX_CAN1_Init()` (w `USER CODE BEGIN 2`):

```c
if (OBC_CAN_Init(&hcan1) != HAL_OK) Error_Handler();
```

wewnątrz `while (1)` (w `USER CODE BEGIN 3`):

```c
OBC_CAN_Process();
```

Usuń pozostałości starych testów z `main.c` tylko wtedy, jeśli duplikują nadawanie CAN. **Nie usuwaj SysTick_Handler.** Zbuduj i wgraj ELF jak wcześniej (OpenOCD/ST-LINK). Jeśli kompilator nie widzi `obc_can.c`, sprawdź istniejący link w STM32CubeIDE.

### 2. ESP32 — szkic pomiarowy

W Arduino IDE otwórz i wgraj `ESP32/SilesiaSat_CAN_Benchmark.ino`. Ustaw monitor portu USB 115200, sprawdź komunikat `READY,BENCH,1`. Program drukuje `SAMPLE,...` raz na sekundę — to format przeznaczony do automatycznego parsowania, nie do ręcznego czytania.

**Zamknij Serial Monitor / minicom / screen / inny program zajmujący port**, zanim uruchomisz Python. Jeden port USB nie może być otwierany przez dwie aplikacje jednocześnie.

### 3. Python na Macu

Rozpakuj katalog testowy, otwórz Terminal i wejdź do `Python`:

```bash
cd ~/Downloads/SilesiaSat_CAN_Benchmark/Python
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m serial.tools.list_ports -v
```

Ostatnia komenda wyświetli rzeczywisty port ESP32, np. `/dev/cu.usbserial-0001` albo `/dev/cu.wchusbserial...`. Wstaw swój port do polecenia poniżej.

**Najpierw test przygotowawczy 30 sekund:**

```bash
python can_bench.py --port /dev/cu.usbserial-0001 --quick
```

**Pełny automatyczny test 15 minut:**

```bash
python can_bench.py --port /dev/cu.usbserial-0001
```

Wyniki pojawią się w `Python/wyniki_CAN/<data>/`:

- `plan.json` — plan faz i parametry eksperymentu;
- `samples.csv` — surowe próbki 1 Hz, do ponownej analizy;
- `events.txt` — wykryte cofnięcia uptime / numeracji;
- `wykres_CAN_15min.png` — wykres 300 DPI do pracy;
- `wykres_CAN_15min.svg` — wersja wektorowa;
- `podsumowanie.json` — średnie, ekstrema i przyrosty liczników.

Do wygenerowania wykresów z istniejącego CSV, bez sprzętu:

```bash
python can_bench.py --plot-only wyniki_CAN/20261121_123456/samples.csv
```

Jeśli przerwiesz `Ctrl+C`, Python próbuje wyłączyć test CAN i zapisuje wyniki częściowe.

## 15-minutowy harmonogram (900 s)

| Faza | Obciążenie | Czas |
|---|---:|---:|
| 1 | 0 fps, stan odniesienia | 60 s |
| 2 | 500 fps | 60 s |
| 3 | 2000 fps | 90 s |
| 4 | 5000 fps | 120 s |
| 5 | 8000 fps | 120 s |
| 6 | MAX, bez limitera | 120 s |
| 7 | 0 fps, regeneracja | 60 s |
| 8–19 | 6 × (10 s MAX + 10 s 0 fps) | 120 s |
| 20 | 3000 fps po impulsach | 90 s |
| 21 | 0 fps, końcowa regeneracja | 60 s |
| **Razem** | | **900 s** |

*FPS zadane* to liczba żądanych ramek na sekundę. *FPS zmierzone* to faktyczna liczba ramek odebranych na ESP32. `MAX` oznacza tryb bez limitu programowego — nie 10000 fps. Pojedyncze polecenia CAN i HEARTBEAT stanowią bardzo mały dodatkowy ruch w pomiarze.

## Co mierzymy i jak interpretować

- `fps`: faktycznie odebrane ramki CAN ID `0x500` / s.
- `kB/s`: `fps * 8 / 1000`, przepustowość **danych użytkowych** (nie całej magistrali CAN).
- `missing`: luki w 32-bitowej numeracji. Mogą wynikać z przepełnienia kolejki lub utraty ramki; same nie dowodzą awarii transceivera.
- `bad`: 4 bajty dopełnienia nie odpowiadają numerowi sekwencji.
- `order`: otrzymany numer mniejszy od oczekiwanego. Wzrost może oznaczać przestawienie nadawania, błąd synchronizacji lub reset — nie należy automatycznie nazywać go błędem magistrali.
- `resets`: podejrzenia cofnięcia numeracji do początku; `EVENT,UPTIME_REWIND` to dodatkowa przesłanka restartu STM32.
- `rxmiss`, `overrun`: utrata po stronie sterownika ESP32.
- `buserr`, `rxerr`, `txerr`: diagnostyka TWAI ESP32.
- `hb_age_ms`: wiek ostatniego odebranego HEARTBEAT w chwili próbki. `hb_gap_ms`: odstęp między dwoma ostatnimi HEARTBEAT. Szukamy przerw >2000 ms mimo zadawanego 1000 ms.

**Nie zakładamy, że wynik >8000 fps = 100% wykorzystania magistrali.** To wymaga pomiaru czasu zajętości CAN analizatorem/oscyloskopem i uwzględnienia bit stuffingu. Dane naszego testu pokazują *dobrą przepustowość aplikacyjną odbioru*.

## Kontrola bezpieczeństwa i protokół

- Każda faza jest ustawiana przez ESP32 za pomocą wiadomości CAN `0x400`, STM32 odpowiada `0x401`.
- `can_bench.py` co ~1 sekundę wysyła ten sam rozkaz jako **keepalive**. Powtórzenia w ramach jednej fazy nie zerują numeracji na OBC.
- Gdy OBC nie otrzyma poprawnego polecenia przez ~6 sekund, automatycznie **wyłącza generator testowy** i odsyła stan STOP.
- Gdy Python utraci łączność z ESP32 lub faza nie zostanie potwierdzona, kończy próbę, podejmuje STOP i zapisuje dotychczasowe dane.
- `phase=0`, `rate=0` przywraca zwykłe `HELLO!` co 3 sekundy. HEARTBEAT jest aktywny zarówno w benchmarku, jak i poza nim.

## Do pracy inżynierskiej

Przeprowadź **minimum 3 pełne pomiary** przy tych samych warunkach: stała długość przewodów, terminacja, zasilanie, konfiguracja CAN (1 Mbit/s), temperatura otoczenia. Opisz topologię stanowiska, wersje firmware, procedurę restartu, czas faz i sposób obliczania przepustowości. Porównaj średnią fps w stanie ustalonym, liczniki błędów, stabilność HEARTBEAT i zachowanie po impulsach. Pamiętaj o ograniczeniach: 1 Hz raportowania, granulatność timera HAL 1 ms, licznik `Queued` po stronie OBC nie jest sprzętowym potwierdzeniem każdej transmisji.

Sugerowany podpis rysunku: **"Przebieg przepustowości odbioru ramek CAN oraz jakości komunikacji okresowej OBC podczas 15-minutowego testu obciążeniowego magistrali 1 Mbit/s"**.
