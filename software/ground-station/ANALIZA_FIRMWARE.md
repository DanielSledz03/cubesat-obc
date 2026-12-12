# Analiza firmware STM32 i ESP32

Analiza obejmuje `cubesat_soft/Core` (STM32 OBC) i `az-delivery/src/main.cpp` (ESP32-WROOM-32 CAN/USB). Firmware nie został zmieniony.

## Rzeczywisty harmonogram OBC

Źródło: `cubesat_soft/Core/Inc/obc_config.h` i `Core/Src/obc_mission.c`.

| Parametr | Wartość | Zachowanie |
|---|---:|---|
| Orbita symulowana | 90 000 ms | cykl zaczyna się oknem kontaktowym |
| Okno kontaktowe | 20 000 ms | pierwsze 20 s każdej orbity |
| Termin autozdjęcia | 180 000 ms | wykonanie tylko przy włączonej automatyce i gotowej SD |
| NTC / IMU / heartbeat | 1 000 ms | IMU jest zatrzymane w SAFE |
| Status OBC | 5 000 ms | tryb, kontakt, pamięci, kamera, IMU, bateria symulowana |
| NTC w SAFE | 5 000 ms | kamera jest przerywana, a SD zatrzymywana |
| Próg baterii SAFE | 3300 mV | dotyczy wyłącznie `simulated_battery_mv` w AUTONOMOUS |

BENCH utrzymuje kontakt. AUTONOMOUS wycisza zwykły downlink poza pierwszymi 20 s, lecz nadal mierzy i zapisuje dane. SAFE blokuje nowe zdjęcia i IMU, przerywa kamerę oraz zatrzymuje microSD.

## Sekwencja kamery

STM32 wysyła diagnostykę `0x133`, a obecny gateway już zamienia ją na JSON `camera_diag`. UI mapuje prawdziwe etapy na sześć kroków operatora:

1. Zasilanie: REQUEST, RELAY_REQUEST, RELAY_ACK.
2. Rozruch: BOOT_WAIT (2000 ms), PING, PONG.
3. Zdjęcie: SNAP, PHOTO_HEADER.
4. Zapis microSD: FILE_OPEN, RECEIVE, FILE_SYNC, POWERDOWN.
5. Transmisja CAN: `0x440/0x441/0x443` oraz postęp składania JPEG po stronie Ground Station.
6. Gotowe: COMPLETE i poprawnie odebrany JPEG.

STM32 sprawdza CRC każdego bloku UART i całego JPEG. Ground Station nie otrzymuje końcowego CRC przez gateway; sprawdza kolejność, rozmiar oraz markery `FF D8` / `FF D9`.

## Dane dostępne bez zmian firmware

- tryb BENCH / AUTONOMOUS / SAFE i `uptime_s`;
- NTC MCU i microSD wraz z ADC;
- akcelerometr, żyroskop i status IMU;
- stan microSD, EEPROM, kamery i symulowanej baterii;
- zdarzenia misji, rekordy EEPROM i odpowiedzi komend;
- etapy i błędy kamery;
- metadane oraz fragmenty JPEG;
- potwierdzony stan GPIO przekaźnika.

## Niezbędne rozszerzenia protokołu

Nie są konieczne do podstawowej obsługi, ale są potrzebne do pełnej realizacji wszystkich widoków bez niepewności:

1. Surowe CAN z gatewaya:

   ```json
   {"type":"can_frame","direction":"rx","id":304,"dlc":8,"data_hex":"0101000000000000","timestamp_ms":123456}
   ```

2. Status harmonogramu OBC: `orbit_elapsed_ms` lub `orbit_epoch_ms`, `orbit_number`, `auto_photo_enabled`, `next_photo_ms`.
3. Trwały `safe_reason_code` w statusie, aby przyczyna SAFE była dostępna po restarcie Ground Station.
4. Telemetria EPS: napięcie, prąd, SOC, stan ładowania i flagi błędów. Obecne `battery_sim_mv` nie może być prezentowane jako pomiar.
5. Pełne statystyki zdjęcia: `capture_ms`, `uart_ms`, rozdzielczość i CRC JPEG przekazane do JSON. Firmware kamery wysyła część tych danych przez `PERF`, ale OBC/gateway nie publikuje wszystkich pól.

Rozszerzenia Mission v2 są addytywne względem komend v1; nowe ramki `0x132` i `0x134` dostarczają czas orbity i potwierdzony stan zdjęcia.
