# SilesiaSat1 Mission Control

Lokalna stacja naziemna dla demonstratora SilesiaSat1: STM32L452RCT6 OBC, zewnętrzny ESP32-WROOM-32 jako most CAN/USB oraz ESP32-S3 kamery. Interfejs ma pięć widoków: Centrum misji, Symulacja orbity, Kamera i zdjęcia, Telemetria oraz Diagnostyka.

## Uruchomienie na macOS

1. Zamknij Serial Monitor w VS Code/PlatformIO i inne programy korzystające z portu ESP32.
2. W Terminalu uruchom:

   ```bash
   cd ~/Desktop/CUBESAT/SilesiaSat1_GroundStation_v3
   bash START_MAC.command
   ```

3. Aplikacja otworzy `http://127.0.0.1:8000`.
4. Kliknij **Połącz stację**, wybierz `/dev/cu.usbserial-*` i kliknij **Połącz**.
5. Jeśli połączenie nie udostępnia komend, pozostaw stronę otwartą i naciśnij `EN` na ESP32. Gateway powinien ogłosić protokół `SilesiaSat1-Mission-v2`.

**Tryb demo** służy wyłącznie do prezentacji interfejsu. Jest stale oznaczony kolorem bursztynowym i nie steruje sprzętem.

Zatrzymanie: `Ctrl+C` w Terminalu. Jeśli port 8000 jest zajęty:

```bash
source .venv/bin/activate
python -m uvicorn server:app --host 127.0.0.1 --port 8080
```

## Praca operatora

- **BENCH** — ręczne komendy, diagnostyka i przycisk „Wykonaj zdjęcie”. Przycisk sam uzbraja przekaźnik, czeka na potwierdzenie ESP32, a następnie wysyła `take_photo`. Ręczne sterowanie przekaźnikiem pozostaje w ustawieniach zaawansowanych.
- **AUTONOMOUS** — orbita 90 s, okno 0–20 s i jedno automatyczne zdjęcie w 45. sekundzie każdej orbity. OBC publikuje numer i sekundę orbity; podczas blackoutu stacja kontynuuje lokalną prognozę i synchronizuje ją po odzyskaniu kontaktu.
- **SAFE** — priorytet alertu, odebrana przyczyna wejścia w SAFE i diagnostyka. Kamera oraz automatyka zdjęć są blokowane zgodnie z firmware’em.

Zdjęcie zapisane przez OBC jest automatycznie kolejkowane do transferu CAN. `OBC_TRANSFER_Process()` wznawia wysyłanie dopiero w oknie kontaktowym. Ground Station sprawdza ciągłość fragmentów oraz markery JPEG, zapisuje kompletny plik w `data/photos/`, pokazuje podgląd i dodaje plik do galerii.

## Dane i zgodność

Backend przy uruchomieniu czyta konfigurację z:

`../cubesat_soft/Core/Inc/obc_config.h`

Jeśli repozytorium firmware nie jest obok aplikacji, stosuje awaryjne wartości Mission v2 i wyraźnie oznacza źródło. Nie są generowane fikcyjne pomiary EPS ani wykonanie zdjęcia bez potwierdzenia OBC.

Pełna analiza firmware’u, mapowanie etapów kamery i wymagane rozszerzenia protokołu znajdują się w [ANALIZA_FIRMWARE.md](ANALIZA_FIRMWARE.md). Format łącza opisuje [PROTOKOL.md](PROTOKOL.md).

## Testy

```bash
cd ~/Desktop/CUBESAT/SilesiaSat1_GroundStation_v3
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m unittest test_v3.py -v
node --check frontend/app.js
```

Testy nie wymagają podłączonego ESP32. Sprawdzają API, WebSocket, walidację komend, telemetrię, odtworzenie JPEG, konfigurację orbity i diagnostykę kamery.

## Architektura

`STM32 OBC ↔ CAN 500 kbit/s ↔ ESP32-WROOM-32 ↔ USB JSONL 921600 ↔ FastAPI/WebSocket ↔ przeglądarka`

Serwer nasłuchuje tylko na `127.0.0.1`. Protokół CAN nie ma uwierzytelniania, dlatego aplikacji nie należy wystawiać publicznie.

## Ważne ograniczenia

- `battery_sim_mv` jest wartością symulowaną, nie pomiarem baterii ani telemetrią EPS.
- Surowe ramki CAN nie są publikowane przez aktualny gateway. Diagnostyka pokazuje ten brak, zamiast tworzyć ramki na podstawie JSON.
- Po dołączeniu stacji w środku blackoutu faza jest niedostępna do pierwszej ramki `MISSION_TIME`; później zegar działa lokalnie od ostatniej synchronizacji.
- Przyczyna SAFE jest znana tylko wtedy, gdy Ground Station odebrała zdarzenie `OVERHEAT` lub `LOW_BATTERY` w bieżącej sesji.
- Potwierdzenie przekaźnika dotyczy stanu GPIO, a nie pomiaru napięcia zasilania kamery.
- Pełne JPEG są ograniczone do 262144 B przez gateway v1.
