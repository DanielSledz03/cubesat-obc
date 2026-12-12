# OBC Camera UART — ESP32-S3 na PCB

Osobny projekt PlatformIO dla ESP32-S3-WROOM-1-N8R8 na OBC.
Nie uruchamia Wi-Fi, Bluetooth, access pointu ani serwera HTTP.
Konfiguracja pinów kamery pochodzi z SilesiaSat1_OBC_Camera_Test.
Sterownik rozpoznaje obsługiwany sensor podczas inicjalizacji; stare opisy projektu wskazywały OV2640.
Nie jest to firmware dla pomocniczego AZ-Delivery. Jego `obc-uart-bridge` pozostaje bez zmian.

## Otwieranie i wgranie

Otwórz cały folder `obc-camera-uart` w VS Code. Kod: `src/main.cpp`.
Konfiguracja platformy 8.0.0, 8 MB flash i Octal PSRAM jest w `platformio.ini`.

Programowanie przez CP2102 płytki AZ-Delivery:

1. Przy wyłączonych zasilaniach odłącz pomocniczy UART GPIO16/17 od STM32.
2. Zewrzyj EN z GND na AZ-Delivery, aby zatrzymać jego procesor.
3. Podłącz GND AZ-Delivery do J2 pin 2 na OBC.
4. Podłącz TX0/GPIO1 AZ-Delivery do J2 pin 3 (ESP_PROG_TX).
5. Podłącz RX0/GPIO3 AZ-Delivery do J2 pin 4 (ESP_PROG_RX).
   Nazwy na AZ-Delivery odnoszą się do jego ESP, dlatego tutaj łączymy TX z TX i RX z RX.
6. AZ-Delivery zasil USB. Włącz normalne zasilanie OBC i domeny CAMERA_3V3_SW.
   Nie łącz pinów zasilania AZ-Delivery z OBC.
7. Na OBC przytrzymaj SW1/BOOT, naciśnij i puść SW_RESET2/RESET ESP, puść BOOT.
8. PlatformIO → Project Tasks → obc_camera_uart → General → Upload.
   Port jest ustawiony na `/dev/cu.usbserial-0001`; zamknij monitor portu przed Upload.
9. Po wgraniu naciśnij RESET ESP na OBC z puszczonym BOOT.
   Reset na AZ-Delivery nie resetuje ESP na OBC.

Nie trzeba kasować firmware'u pomocniczego ESP ani programować STM32 przez CP2102.
UART0 programowania kamery jest osobny od jej połączenia ze STM32.
Na czas wgrywania oprogramowanie STM32 nie może resetować ani wyłączać kamery.

## UART do STM32 — połączenia już na PCB

115200 baud, 8N1, bez sprzętowego flow control.

| STM32 USART1 | ESP UART1 | Droga |
|---|---|---|
| PA9 TX | GPIO2 RX | R16, translator U1 |
| PA10 RX | GPIO1 TX | translator U1, R_CAM_TX1 |

UART0 ESP32-S3 (GPIO43 TX / GPIO44 RX) na J2 służy programowaniu i logom diagnostycznym.
Nie przyjmuje komend PING/SNAP — te obsługuje wyłącznie wewnętrzny UART1 do STM32.
Po zakończeniu wgrywania odłącz przewody J2 od AZ-Delivery, usuń EN–GND na AZ-Delivery
i przywróć most STM32 PB10 -> GPIO16, PB11 <- GPIO17, GND -> GND.

## Protokół v1

Komendy ASCII zakończone LF (`\n`); CR przed LF jest akceptowane.
Brak samoczynnych komunikatów na UART do STM32. Logi ESP są na UART0.
Liczby są dziesiętne, CRC to 8 cyfr szesnastkowych.

1. STM32 wysyła `PING\n`. ESP odpowiada `PONG OK 0x0\n` lub
   `PONG CAMERA_ERROR 0x<kod>\n`.
2. STM32 wysyła `SNAP\n`.
3. ESP odrzuca oczekującą starą klatkę, pobiera następną JPEG i wysyła:
   `PHOTO <id> <liczba_bajtow> <crc32_calego_JPEG> <szerokosc> <wysokosc>\n`.
4. STM32 sprawdza nagłówek, przygotowuje odbiór, wysyła `READY <id>\n`.
5. ESP wysyła nagłówek `DATA <id> <numer_bloku> <dlugosc> <crc32_bloku>\n`,
   następnie **dokładnie dlugosc surowych bajtów JPEG**. Długość <=512, numeracja od 0.
   Nie ma separatora po danych binarnych. JPEG może zawierać dowolne znaki, także LF.
6. STM32 odbiera pełny blok, sprawdza CRC, zapisuje/przekazuje go dalej, dopiero potem
   wysyła `ACK <id> <numer_bloku>\n`. Nie potwierdza przed opróżnieniem bufora.
7. Po potwierdzeniu ostatniego bloku ESP wysyła `END <id>\n`.
   STM32 weryfikuje łączną długość i CRC obrazu.

CRC: CRC-32/ISO-HDLC, reflected polynomial 0xEDB88320, init 0xFFFFFFFF,
xorout 0xFFFFFFFF (zgodne z Python `zlib.crc32`).

Przed każdym ACK ESP czeka maksymalnie 5 sekund. Błędna komenda/potwierdzenie lub timeout
przerywa transfer i zwalnia klatkę. Komenda `ABORT\n` w oczekiwaniu przerywa transfer.
W stanie bezczynności ABORT zwraca `IDLE\n`.
Błędy: `ERR <id> <powod>\n`; id=0 dla nieznanych komend w stanie bezczynności.
Powody obejmują CAMERA_INIT, CAPTURE, NOT_JPEG, TOO_LARGE, ACK_TIMEOUT,
EXPECTED_ACK, ABORTED, UNKNOWN_COMMAND. Brak automatycznych retransmisji w tej wersji.
Po błędzie CRC STM32 wysyła ABORT, odbiera ERR, odrzuca niekompletny plik i może wysłać nowe SNAP.
Po utracie synchronizacji odbiornik musi zakończyć odbiór z timeoutem i opróżnić strumień
przed nowym PING/SNAP. Nigdy nie zapisuje niepełnego zdjęcia jako poprawnego.
Odbiornik powinien ograniczać linię do 80 znaków, obraz do 524288 bajtów i mieć timeout
co najmniej 10 sekund na wykonanie zdjęcia oraz 2 sekundy na blok.

Przykład struktury wymiany (rozmiary/CRC są symboliczne):

```text
STM -> SNAP
ESP -> PHOTO 1 <rozmiar> <CRC> 640 480
STM -> READY 1
ESP -> DATA 1 0 512 <CRC_bloku>
ESP -> [512 bajtow binarnych]
STM -> ACK 1 0
...kolejne bloki...
ESP -> END 1
```

## Zachowanie kamery i ograniczenia

JPEG VGA z PSRAM, QVGA bez PSRAM, quality=15. Maksymalny zaakceptowany JPEG: 512 KiB.
Jedna klatka w pamięci ESP. Zdjęcia są pobierane i wysyłane tylko na komendę SNAP.
Sensor pozostaje zainicjalizowany; ta wersja nie wyłącza jego zasilania pomiędzy komendami.
Nie mierzy czasu ekspozycji i nie zapewnia sprzętowego wyzwalania migawki.
Przy 115200 baud 30 KiB to minimum około 2,7 s na jednym łączu, a przy przekazywaniu
bloków dalej i potwierdzaniu po wysłaniu czas może wynosić ponad 5 s.

Istniejący program STM32 z testami IMU/EEPROM/NTC NIE implementuje jeszcze tego protokołu.
Należy dopisać jego odbiornik przez huart1 i przekazywanie danych przez huart3 do Maca.
Na czas transferu JPEG należy wstrzymać tekstowe logi STM32 na huart3, by nie mieszały się
z binarną zawartością pliku. Monitor tekstowy PlatformIO nie zapisuje JPEG — potrzebny
będzie odbiornik na komputerze. Te dwa elementy nie są częścią tego projektu ESP.

## Weryfikacja

Projekt skompilowano lokalnie przez PlatformIO. Nie wgrano go na sprzęt.
Test UART i wykonanie zdjęcia wymagają uruchomienia na OBC oraz implementacji odbiornika STM32.
