# SilesiaSat1 — długotrwały test autonomiczny OBC

## 1. Rozpoznanie projektu i granice zmian

| Komponent | Katalog / pliki | Istniejące mechanizmy wykorzystane w teście |
|---|---|---|
| STM32L452RCT6 | `cubesat_soft/Core`, projekt `cubesat_soft/STM32CubeIDE` | Harmonogram orbitalny, BENCH/AUTONOMOUS/SAFE, ADC termistorów, IMU, CAN, EEPROM M24256E, FatFs, UART kamery, CRC-32, kolejka JPEG na microSD. |
| ESP32-S3 kamery | Firmware nie występuje w dostarczonym ZIP | Pozostawić obecnie wgrany firmware bez zmian. `obc_camera.c/.h` to odbiornik UART na STM32, nie firmware ESP32-S3. |
| Emulator EPS/COMMS | `az-delivery 2/src/main.cpp`, `platformio.ini` | ESP32-WROOM-32, TWAI/CAN 500 kbit/s, przekaźnik zasilania kamery, bramka CAN–USB. |
| Dotychczasowa GS | `SilesiaSat1_GroundStation_v3 3/server.py`, `frontend/` | Zachowana bez zmian; osobny rejestrator CLI wykorzystuje ten sam sprzęt bramki. |

Przed zmianami stwierdzono, że standardowy transfer potwierdzał JPEG na poziomie bramki, a zapis `S1LOG.CSV` mógł być pomijany podczas odbioru obrazu. Test wprowadza osobny trwały dziennik i oddzielny transport potwierdzany przez komputer. Nie zmieniono poleceń, baud rate ani formatu bloków UART kamery. Stary transport CAN pozostaje dostępny poza testem. Nie uruchamiać jednocześnie GUI GS i CLI (jeden port szeregowy).

## 2. Przygotowanie i flashowanie

1. Zabezpiecz oryginalny firmware, dane microSD i konfigurację. Użyj sprawnej karty FAT32, najlepiej dedykowanej badaniu. Sprawdź IMU, NTC, EEPROM, działanie kamery i przekaźnika w BENCH; nie może być zaległych niedostarczonych zdjęć. Wgraj oba poniższe komponenty; nie flashuj ESP32-S3. Zachowaj istniejące połączenia i terminację CAN.
2. STM32CubeIDE: File → Import → Existing Projects into Workspace; wskaż `cubesat_soft/STM32CubeIDE`, nie kopiuj projektu bez jego nadrzędnych katalogów. Projekt `SilesiaSat1_OBC`, konfiguracja Debug, Project → Clean i Build Project. FatFs jest już w archiwum. Nie regeneruj kodu z `.ioc`, aby nie nadpisać zmian. Wgraj przez ST-LINK (Run/Debug lub STM32CubeProgrammer z nowo zbudowanym ELF). Nie używaj starego ELF; katalogi build zostały celowo pominięte w wydaniu.
3. Emulator EPS/COMMS: z katalogu głównego wydania, przy zainstalowanym PlatformIO:

```sh
cd 'az-delivery 2'
pio run -e az-delivery-921600
pio run -e az-delivery-921600 -t upload --upload-port /dev/cu.usbserial-0001
cd ..
```

Port dostosuj do rzeczywistego urządzenia (`ls /dev/cu.*` na macOS). Domyślna szybkość USB nowego CLI to 921600, zgodna z tym profilem PIO. Inne istniejące profile wymagają zgodnego `--baud`. Nie zmieniaj UART ESP32-S3.

4. Zainstaluj zależności rejestratora i analizy (macOS/Linux):

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-autonomous.txt
```

## 3. Uruchomienie, zatrzymanie, ponowne połączenie

Z katalogu `cube/`:

```sh
python run_autonomous_test.py --port /dev/cu.usbserial-0001 --duration 6h --image-every-cycles 1 --output results
```

Skrypt wypisuje UUID `run_id`. Zapisz go. STM32 zatwierdza profil i sam wykonuje harmonogram. Krótsza próba integracyjna przed docelowym badaniem jest zalecana, np. `--duration 5m`. Dane krótkiej próby mają własny UUID i nie należy mieszać ich z pomiarem docelowym.

| Opcja | Domyślnie | Znaczenie / zakres |
|---|---|---|
| `--duration` | 6h | 1 s–7 dni, zadany okres pomiarów |
| `--orbit` | 90s | 2–255 s, całe sekundy |
| `--window` | 20s | 1 s do mniej niż cykl, całe sekundy; okno na początku cyklu |
| `--period` | 1s | 250 ms–60 s, nie dłużej niż próba |
| `--image-every-cycles` | 1 | 1–65535; pierwszy cykl i potem co N cykli, żądanie w połowie cyklu |
| `--max-retries` | 8 | 0–30, ponowienia pojedynczej ramki po braku ACK |
| `--drain-cycles` | 2 | 0–20 dodatkowych długości cyklu na przesłanie ostatnich JPEG, bez nowych zadań pomiarowych |
| `--output` | results | katalog nadrzędny wyników |

Dla domyślnego profilu: 240 pełnych cykli, 240 planowanych zdjęć, 21 600 planowanych próbek. Są to wartości planu, nie wyniki. Ostatnie zdjęcie może wymagać następnego okna, dlatego po 6 h pomiarów STM32 może kontynuować fazę opróżniania kolejki przez maksymalnie 180 s. Czas pomiaru i rzeczywisty czas całej pracy są raportowane osobno.

- Ctrl+C **odłącza rejestrator, nie zatrzymuje OBC**. Po ponownym podłączeniu: `python run_autonomous_test.py --resume UUID --output results --port /dev/cu.usbserial-0001`.
- Aby zakończyć wcześniej, najpierw zakończ poprzedni proces rejestratora (Ctrl+C), potem `python run_autonomous_test.py --stop UUID --output results --port /dev/cu.usbserial-0001`. Poczekaj na końcowy dziennik i wyłączenie kamery. Wcześniejsze zakończenie nie jest PASS.
- Po zapisaniu wyników zwolnij blokadę testu: `python run_autonomous_test.py --release UUID --output results --port /dev/cu.usbserial-0001`. Nie zaczynaj kolejnego testu bez zwolnienia blokady. Nie usuwaj ręcznie pliku blokady podczas pracy karty.
- Jeżeli STM32 niespodziewanie się zresetuje, test nie jest automatycznie wznawiany: pozostaje zablokowany w stanie zakończonym, zachowuje dostępny dziennik, raportuje restart i nie dostaje PASS. Po odzyskaniu danych można jawnie użyć `--release UUID --force-release`. W SAFE lub przy awarii karty może być niezbędne odczytanie microSD po bezpiecznym wyłączeniu zasilania. Przerwanie hosta i reset STM32 są różnymi przypadkami.

## 4. Implementacja i trwałość

STM32 realizuje harmonogram niezależnie od hosta. Lokalny testowy dziennik `XXXXXXXX.JRN` (8 cyfr heksadecymalnych tokenu z `manifest.json`) zawiera numer rekordu, boot_id, uptime, cykl, fazę i pola pomiarowe. Każdy rekord ma 256 B (252 B ASCII z wypełnieniem zerami + CRC-32 LE). Podczas odbioru JPEG wykorzystywana jest kolejka RAM 128 rekordów; po zwolnieniu SD rekordy są zapisywane i synchronizowane. Utrata rekordów jest liczona, a brak rekordów po nagłym resecie wykrywany na podstawie sekwencji/niepełnego zakończenia. To nie jest gwarancja bezstratności przy zaniku zasilania. `S1LOG.CSV` pozostaje zgodny z oryginałem. EEPROM nadal wykorzystuje istniejący dziennik pierścieniowy zdarzeń, nie zapisuje próbek 1 Hz.

UUID identyfikuje przebieg po stronie komputera; w CAN i nazwie pliku STM32 używa niezerowego tokenu 32-bitowego skojarzonego z UUID. Istniejąca nazwa dziennika nie jest nadpisywana. `boot_id` pochodzi z trwałego licznika EEPROM, reset flags z RCC. STM32 zapisuje rzeczywiste odczyty NTC/IMU. Napięcie akumulatora nadal jest **symulowane** przez demonstrator. Potwierdzenie przekaźnika to stan logiczny, nie pomiar napięcia na zasilaniu kamery. Czas wykonania zdjęcia widziany przez STM32 (SNAP → PHOTO header) nie jest fizycznym czasem ekspozycji; opcjonalne czasy PERF pochodzą z istniejącego protokołu, jeżeli kamera je raportuje.

Testowy transport CAN: 0x448 META, 0x449 DATA, 0x44A ACK z photo_id, 0x44B END, 0x44C CRC-32 zweryfikowany wcześniej przez STM32 na UART. Oddzielny kanał od legacy 0x440–0x443. JPEG jest potwierdzany dopiero po zapisie na komputerze, porównaniu CRC-32 i dekodowaniu Pillow. Host oblicza SHA-256. Transfer stop-and-wait jest wstrzymywany poza oknem i gdy brak heartbeat rejestratora (4 s), wznawia się od offsetu. Nieudana transmisja nie tworzy `.OK`. `S1TEST.LCK` zapobiega przekazaniu zdjęć starym transportem po nieoczekiwanym resecie. Nowe polecenia CAN 0x20–0x2C są przeznaczone dla profilu, startu, stopu, odczytu dziennika, zwolnienia i heartbeat. Dziennik pobierany jest przez ramki 0x137/0x138 z CRC-16, 0x139 raportuje dostępne rekordy; 0x135/0x136/0x13A raportują tożsamość i status. Stan diagnostyczny i odczyt dziennika to łącze stanowiska testowego, nie symulowany downlink JPEG. Dane są odtwarzane od trwałego indeksu, także po rozłączeniu.

## 5. Wyniki

`results/<UUID>/` powstaje dopiero przy rzeczywistym uruchomieniu CLI. CSV są rozdzielone przecinkiem, UTF-8. Czasy hosta UTC ISO 8601 oznaczają odbiór lub rejestrację, nie chwilę pomiaru, gdy odtwarzany jest backlog. Czasy `_ms` po stronie OBC odnoszą się do zegara danego boot_id, chyba że nazwa zawiera `elapsed`, `duration` lub `period`. Puste pola oznaczają brak potwierdzonego pomiaru/zdarzenia. Nigdy nie uzupełnia się ich syntetycznymi wartościami.

- `run_summary.csv`: jeden wiersz; profil, wersje, przyczyna resetu, czas planowany i zmierzony, liczba cykli pełnych i rozpoczętych, zdjęcia planowane/zgłoszone przez kamerę/odebrane przez UART/zapisane/przesłane/zweryfikowane/uszkodzone, skuteczność, czasy obrazowania, restarty, błędy, brakujące próbki, przerwy, stan kompletności SD, czasy trybów, wynik. `transmission_success_pct` odnosi się do zapisanych JPEG, natomiast `end_to_end_success_pct` do wszystkich zaplanowanych zdjęć. `host_end_estimated` to oszacowanie na podstawie zegara STM32 i startu hosta; `host_end_observed` to moment odczytania końca. `PASS` wymaga pełnego końcowego dziennika i braku rozbieżności; błędy krytyczne, reset, uszkodzenia lub awarie oznaczają `FAIL`, niekompletna próba bez nich `PARTIAL`. Błędy są oceniane konserwatywnie. Ostatni częściowy cykl nie jest liczony jako pełny.
- `telemetry.csv`: jeden wiersz na próbkę SD, statusy i surowe wartości czujników oraz przeliczone jednostki, numer sekwencyjny, liczniki. `mode`: 1 BENCH, 2 AUTONOMOUS, 3 SAFE. `phase`: 1 pomiary, 2 opróżnianie, 3 zakończony. `contact`: logiczne okno, nie gwarancja połączenia. `camera_power_commanded`: 1 gdy potwierdzone ON przed żądaniem OFF, 0 w OFF, puste w stanach przejściowych. `station_ready`: aktualny heartbeat.
- `events.csv`: zdarzenia OBC i hosta; kod, opis, poziom, kontekst zadania/zdjęcia oraz wartości diagnostyczne. Hostowe zdarzenia mogą nie mieć czasu OBC lub cyklu. `record_seq` to numer rekordu dziennika.
- `images.csv`: jeden wiersz na planowane zdjęcie, z czasami obserwowanych etapów, nazwą, rozmiarem, CRC-32, SHA-256, rozdzielczością, fragmentami, ponowieniami i wynikiem. `OK` wymaga końca transferu na OBC oraz zgodnego, poprawnego JPEG na hoście. `SAVED` nie oznacza dostarczonego obrazu. `capture_end_observed_ms` to odbiór nagłówka PHOTO, nie czas ekspozycji. `camera_capture_reported_us` i `camera_uart_reported_us` są surowymi czasami w mikrosekundach z komunikatu `PERF` kamery. Liczba `can_fragments` jest końcowym numerem sekwencji danych; `retransmissions` dotyczy ponowień CAN. `uart_fragments` to zweryfikowana liczba bloków UART.
- `communication.csv`: próbki liczników CAN (TX przyjęte do kolejki HAL, nie pomiar wszystkich ramek na przewodzie), UART, błędów, ponowień i timeoutów, brakujących próbek oraz heartbeat. `gateway_can.csv`: okresowe liczniki bramki z kontrolera TWAI, odrębne od licznika STM32. Błędy/sekwencje transportu zapisane również w `events.csv`.
- `journal.csv`: trwała źródłowa projekcja dziennika OBC, z indeksem i polami liczbowymi; umożliwia odbudowę CSV bez duplikatów po awarii aplikacji. `host_events.csv`: zdarzenia hosta, w tym restarty i błędy połączenia. `received.csv`: trwałe potwierdzenia JPEG. `manifest.json`: metadane i konfiguracja, nie służy do zapisu próbek. `photos/`: JPEG i pliki częściowe/odrzucone. Bufory CSV są opróżniane i synchronizowane podczas zapisu; podsumowanie i zdjęcia są okresowo aktualizowane atomowo.

## 6. Analiza

Po zakończeniu rejestratora:

```sh
python analyze_autonomous_test.py results/UUID --format svg
```

Jeżeli część dziennika nie została odebrana, wyłącz bezpiecznie stanowisko, skopiuj plik JRN z microSD i wykonaj:

```sh
python analyze_autonomous_test.py results/UUID --sd-journal /sciezka/XXXXXXXX.JRN --format svg
```

Analizator sprawdza CRC każdego rekordu i zgodność z dotychczasową kopią. Nie generuje brakujących danych. Sam import dziennika nie zastępuje dostarczenia JPEG. W `analysis/` powstają `analysis_summary.csv`, `metrics.csv`, `errors_by_type.csv`, `missing_tasks.csv` i wykresy: `01_temperatures`, `02_telemetry_intervals`, `03_images_per_cycle`, `04_imaging_stages`, `05_events_timeline`, `06_host_errors_restarts`. Dostępny również format PNG.

## 7. Ograniczenia i weryfikacja sprzętowa

Nie przeprowadzono kompilacji docelowej ARM ani ESP32 (brak odpowiednich toolchainów), flashowania i próby fizycznej. Testy hostowe i kontrola składni nie zastępują kompilacji i testu na sprzęcie. Przed 6 h zweryfikuj użycie RAM/Flash, czas zapisu i odczytu SD, maksymalne opóźnienie czujników, rzeczywistą wydajność CAN przy rozmiarach JPEG, wznowienie po kilku oknach, utratę hosta i reset STM32. Nie wiadomo, czy wszystkie zdjęcia zmieszczą się w oknach 20 s; kolejka oraz końcowa faza mają to rozliczyć, a nie gwarantować PASS. Brak firmware ESP32-S3 uniemożliwia potwierdzenie jego wersji i porównanie jego binariów. Nie zmieniono żadnego pliku tego modułu. Dane syntetyczne używane są wyłącznie w testach jednostkowych w katalogach tymczasowych. W archiwum nie ma nowego katalogu wyników pomiarowych.

## Załącznik: dokładne nagłówki głównych CSV

**telemetry.csv**

```text
run_id,host_timestamp,boot_id,obc_uptime_ms,orbit_cycle,phase,telemetry_seq,mode,contact,ntc_mcu_raw,ntc_sd_raw,ntc_mcu_status,ntc_sd_status,acc_x_raw,acc_y_raw,acc_z_raw,gyro_x_raw,gyro_y_raw,gyro_z_raw,imu_valid,simulated_battery_mv,camera_state,sd_ready,can_rx_errors,uart_errors,sd_errors,eeprom_errors,can_tx_queued,can_rx_frames,image_retries,uart_rx_bytes,uart_tx_bytes,station_ready,can_error_flags,transfer_errors,journal_lost,can_tx_errors,imu_errors,can_esr,window_number,ntc_mcu_c,ntc_sd_c,camera_power_commanded,acc_x_g,acc_y_g,acc_z_g,gyro_x_dps,gyro_y_dps,gyro_z_dps
```

**events.csv**

```text
run_id,host_timestamp,boot_id,obc_uptime_ms,orbit_cycle,phase,record_seq,level,event_code,description,value,detail,task_cycle,photo_id
```

**images.csv**

```text
run_id,image_id,orbit_cycle,planned_elapsed_ms,planned_uptime_ms,request_ms,relay_request_ms,power_on_ack_ms,camera_ready_ms,capture_start_ms,capture_end_observed_ms,uart_start_ms,uart_end_ms,sd_saved_ms,power_off_request_ms,power_off_ack_ms,can_start_ms,can_end_ms,photo_id,filename,jpeg_bytes,crc32_obc,crc32_host,sha256,uart_fragments,can_fragments,retransmissions,jpeg_decoded,width,height,host_received_at,host_filename,camera_capture_reported_us,camera_uart_reported_us,status,error
```

**communication.csv**

```text
run_id,host_timestamp,boot_id,obc_uptime_ms,orbit_cycle,phase,telemetry_seq,can_tx_queued,can_rx_frames,can_rx_errors,can_error_flags,uart_rx_bytes,uart_tx_bytes,uart_errors,image_retries,transfer_errors,station_ready,missing_telemetry_since_previous,journal_lost,can_tx_errors,imu_errors,can_esr,image_ack_timeouts,camera_timeouts
```

**journal.csv**

```text
index,host_timestamp,type,record_seq,boot_id,obc_uptime_ms,orbit_cycle,phase,v01,v02,v03,v04,v05,v06,v07,v08,v09,v10,v11,v12,v13,v14,v15,v16,v17,v18,v19,v20,v21,v22,v23,v24,v25,v26,v27,v28,v29,v30,v31,v32,v33
```

**host_events.csv**

```text
host_timestamp,boot_id,obc_uptime_ms,event_code,level,description,count
```

**received.csv**

```text
photo_id,host_received_at,filename,jpeg_bytes,crc32_host,sha256,jpeg_decoded,width,height
```

