# Badanie magistrali CAN: metodyka i dokumentacja

## Cel

Ocena efektywnej przepustowości klasycznej magistrali CAN w demonstratorze OBC CubeSat przy nominalnych 500 kbit/s i 1 Mbit/s oraz sprawdzenie ciągłości komunikacji kontrolnej podczas różnych obciążeń.

## Sprzęt i tor danych

- OBC: płytka z STM32L452RCT6 i interfejsem CAN1 / transceiver TCAN3413.
- Stacja testowa: ESP32-WROOM-32 z kontrolerem TWAI i modułem CAN SN65HVD230, TX GPIO17 i RX GPIO16.
- MacBook / macOS: skrypt Python `can_bench.py`, port USB ESP32 (przykład `/dev/cu.usbserial-0001`), biblioteki pyserial/NumPy/Pandas/Matplotlib.
- Fizyczna sieć CAN: CAN_H, CAN_L, wspólna masa i właściwe terminatory na końcach (zalecane pomiarowo 2×120 Ω, wynik równoległy ~60 Ω przy wyłączonym zasilaniu).
- OBC generował klasyczne 8-bajtowe ramki o identyfikatorze 0x500 zawierające kontrolowaną sekwencję; ESP32 liczył odbiór oraz luki i błędy. W tle działały HEARTBEAT OBC ID 0x100 i komendy sterujące.
- Sterowanie: USB z Pythona → ESP32 → CAN 0x400 (SET) → STM32, potwierdzenie na 0x401 → ESP32 → Python.

## Harmonogram 900 sekund / 21 faz

| Faza | Obciążenie | Czas |
|---|---|---:|
| 1 | 0 fps, obserwacja początkowa | 60 s |
| 2 | 500 fps | 60 s |
| 3 | 2000 fps | 90 s |
| 4 | 5000 fps | 120 s |
| 5 | 8000 fps | 120 s |
| 6 | MAX ciągły | 120 s |
| 7 | STOP, regeneracja | 60 s |
| 8–19 | sześć cykli 10 s MAX + 10 s STOP | 120 s |
| 20 | 3000 fps | 90 s |
| 21 | 0 fps, końcowy STOP | 60 s |

Obie konfiguracje wykonywały dokładnie ten sam plan. Różnica dotyczyła nominalnej prędkości CAN na OBC i ESP32. Rejestracja próbki raz na sekundę; rzeczywisty przebieg otrzymano odpowiednio w `01_CAN/01_1Mbit...` i `01_CAN/02_500kbit...`.

## Wersja oprogramowania i ważne rozwiązania

- CAN v1.3: `STM32/obc_can.c` (naprawa błędnego watchdog timeout wskutek pobrania `HAL_GetTick()` przed przetworzeniem nowych komend CAN).
- Szkic ESP32 z zestawu CAN v1.3 oparty o v1.1, Python z zestawu v1.3 oparty o v1.2.
- Kolejkowanie TX: w STM32 zachowano wolną skrzynkę nadawczą CAN do ramek kontrolnych, `TransmitFifoPriority=ENABLE` zapobiegał zmianie kolejności nadawania testowych ramek.
- Parametry 500 kbit/s: CAN preskaler 6 przy założeniu CAN clock 48 MHz, BS1 13 TQ, BS2 2 TQ; 1 Mbit/s: preskaler 3. W razie odtwarzania sprawdzić rzeczywisty zegar APB1 / bxCAN.
- Testy wykonano osobno, nie równocześnie.

## Sposób liczenia

- `fps`: liczba poprawnie odebranych ramek testowych w oknie pomiarowym, nie żądana szybkość `target_fps`.
- Średnia MAX 120 s: średnia z próbek tej fazy po pominięciu pierwszych dwóch raportów przejściowych (procedura w załączonym kodzie analizy).
- `missing`, `bad`, `overrun`, `buserr`: liczniki diagnostyczne aplikacji/sterownika odbiornika, oceniane według ich zmian, nie jako gwarancja całkowitego braku zjawisk fizycznych.
- `hb_gap_ms`: zaobserwowany odstęp HEARTBEAT; `hb_age_ms`: wiek ostatniego odebranego HEARTBEAT w chwili próbki, **nie** latencja jednokierunkowa.
- Skrypty wykresów rysują surowe punkty bez generowania danych i bez wygładzania.

## Wyniki kontrolne

| Metryka | 500 kbit/s | 1 Mbit/s |
|---|---:|---:|
| Próbki CSV | 903 | 903 |
| Ramki testowe łącznie | 2 238 817 | 3 556 895 |
| MAX 120 s średnio | 4177,5 ramek/s | 8392,6 ramek/s |
| MAX chwilowe | 4218 ramek/s | 8495 ramek/s |
| Braki sekwencji wykryte | 0 | 0 |
| Błędne dane wykryte | 0 | 0 |
| Przyrost licznika błędów magistrali | 0 | 0 |
| Maks. zanotowany odstęp HEARTBEAT | 1001 ms | 1001 ms |

Różnica 8392,6 / 4177,5 ≈ 2,01×. Przy 500 kbit/s żądane 5000 i 8000 fps przekraczały osiągalne tempo nadawania; ich nieosiągnięcie NIE oznacza automatycznie utraty ramek.

## Uwaga metadanych

Plik `01_CAN/02_500kbit.../oryginalne_dane/plan.json` nadal ma `"bitrate": 1000000`. Wynika to z niezmienionej stałej Pythona po przestawieniu sprzętu na 500 kbit/s. Jest to ograniczenie identyfikowalności konfiguracji w metadanych; rozpoznanie rzeczywistej szybkości opiera się na relacji użytkownika i kształcie pomiarów, nie na analizatorze logicznym.
