# Protokol CAN SilesiaSat1, Mission v2 (500 kbit/s)

Wszystkie ID standardowe (11 bitów), klasyczny CAN, max 8 bajtów, little-endian. Stare ESP32 rozumie tylko HELLO/ACK, NTC i IMU; **nowe polecenia wymagaja aktualizacji jego firmware**.

## Telemetria OBC -> ESP32

| ID | DLC | Data |
|---|---:|---|
| 0x100 | 8 | [ver=1, mode, uptime_s uint32LE, flags, hb_seq] |
| 0x110 | 4 | [ADC_MCU low, high, status, seq] |
| 0x111 | 4 | [ADC_SD low, high, status, seq] |
| 0x120 | 8 | [ax16LE, ay16LE, az16LE, seq, 0] |
| 0x121 | 8 | [gx16LE, gy16LE, gz16LE, seq, 0] |
| 0x122 | 4 | [imu_state, i2c_addr, WHO_AM_I, errors_low] |
| 0x123 | 6 | ASCII `HELLO!` |
| 0x124 | 3 | ASCII `ACK` (ESP32 -> OBC) |
| 0x130 | 8 | [mode, contact, sd_ready, eeprom_ready, camera_state, imu_state, **sim**_battery_mV_LE16] |
| 0x131 | 8 | [event_code, mode, 0, 0, value_u32LE] |
| 0x132 | 8 | [ver, flags, orbit_number_u32LE, orbit_second, pending_photos] |
| 0x133 | 8 | Diagnostyka kamery: [version, stage, result, reason, detail_u32LE] |
| 0x134 | 8 | [ver, photo_status, orbit_u16LE, photo_id_or_error_u32LE] |

Flagi 0x132: bit0 kontakt, bit1 harmonogram zdjęć aktywny, bit2 wymuszony
blackout, bit3 aktywna maszyna kamery. `photo_status`: 0 brak, 1 zaplanowana,
2 w trakcie, 3 oczekuje na transmisję, 4 dostarczona, 5 błąd.

Skale IMU: ACC +-2g: 0.000061g/LSB, GYRO +-250 dps: 0.00875 dps/LSB. NTC: dzielnik R=10k do 3V3, NTC10k B3950 do GND; ADC 12-bit. Sam IMU ma ODR104Hz, ale STM odczytuje ostatnia probke co 1 sekunde.

## Komendy GUI -> OBC

`0x400` DLC8: `[version=1, opcode, txid, arg, value uint32LE]`.

`0x401` DLC8: `[version=1, opcode, txid, response_code, value uint32LE]`.

Opcode:

- `0x01` GET_STATUS; wynik bity: 0..7 mode, bit8 contact, bit16 SD, bit17 EEPROM, bit18 IMU.
- `0x02` SET_MODE; value: 1 BENCH, 2 AUTONOMOUS, 3 SAFE.
- `0x03` SET_BLACKOUT; value 1/0, symulowane wylaczenie downlinku. OBC dalej odbiera komendy; to nie fizyczna utrata CAN.
- `0x04` TAKE_PHOTO; wymaga microSD/FatFs, nieaktywnego capture i obslugi przekaźnika i ESP32-S3.
- `0x05` DUMP_LOGS; rozpoczyna zrzut pierscienia zdarzen EEPROM w 0x430 (nie jest to jeszcze pobieranie calego S1LOG.CSV).
- `0x06` SET_BATTERY_MV; 2500..4500, **WARTOSC SYMULOWANA**, nie napiecie EPS. W AUTO ponizej 3300mV przechodzi do SAFE.
- `0x07` PING; odpowiedz stała sygnatura 0x53314F42.
- `0x08` SET_AUTO_PHOTO; zgodność BENCH. AUTONOMOUS włącza automat razem z trybem i odrzuca próbę jego wyłączenia.
- `0x09` GET_PHOTO; value numer JPG (1..999999), kolejkuje wysylanie.

Response_code: 0 OK, 1 bad arg, 2 unsupported, 3 busy, 4 no storage, 5 not ready. Po simulated blackout 0x03 ACK jest probowany przed wyciszeniem downlinku.

## Sterowanie przekaźnikiem kamery (CAN lokalny nawet poza oknem)

0x410 OBC->ESP32 `[1, 1 (POWER), txid, 1=ON/0=OFF, 0,0,0,0]`

0x411 ESP32->OBC `[1, 1 (POWER), txid, 0=OK/nonzero error, actual_state,0,0,0]`

Odłączenie zasilania wykonuje zewnętrzny ESP32. Wylaczenie jest zlecane po poprawnym zapisaniu JPG i po błędach; OBC nie zakłada, ze przekaźnik przełączył, dopóki nie ma potwierdzenia.

### Diagnostyka kamery 0x133

`stage`: 1 REQUEST, 2 RELAY_REQUEST, 3 RELAY_ACK, 4 BOOT_WAIT, 5 PING,
6 PONG, 7 SNAP, 8 PHOTO_HEADER, 9 FILE_OPEN, 10 RECEIVE, 11 FILE_SYNC,
12 POWERDOWN, 13 COMPLETE, 14 ERROR.

`reason` dla ERROR: 1 RELAY_REJECTED, 2 RELAY_TIMEOUT, 3 UART_TX,
4 UART_RX, 5 UART_OVERRUN, 6 REPLY_TIMEOUT, 7 ESP_ERROR, 8 PROTOCOL,
9 IMAGE_SIZE, 10 SD_BEGIN, 11 DATA_HEADER, 12 SEQUENCE, 13 BLOCK_LENGTH,
14 BLOCK_CRC, 15 SD_WRITE, 16 END, 17 IMAGE_CRC, 18 SD_END, 19 ABORTED,
20 POWERDOWN_TIMEOUT, 21 RELAY_REQUEST.
W ramce ERROR `detail` ma format `txid:failed_state:error_detail:reason`.
`error_detail` jest kodem HAL UART albo FatFS (`FRESULT`) zależnie od powodu.
Ta sama spakowana wartość jest wysyłana jako `value` zdarzenia PHOTO_ERROR.

STM32 czeka 2000 ms po potwierdzonym załączeniu przekaźnika, usuwa dane i
błędy UART powstałe przy rozruchu, po czym rozpoczyna protokół
`PING/PONG`, `SNAP`, `PHOTO/DATA/ACK/END`. Timeout odpowiedzi wynosi 10 s,
timeout pojedynczego bloku 2,5 s, a ACK przekaźnika 2,5 s.

## Pobieranie dziennika EEPROM

0x430 DLC8: `[slot_low, slot_high, frag_index 0..7, 4, payload[4]]`. Rekord 32 bajty jest przesyłany w 8 ramkach. Rekord ma CRC16-CCITT (bajty 24..25), numer seq (8..11), boot_count (12..15), uptime_ms (4..7), kod zdarzenia (3), payload 8 (16..23). Odbiorca powinien sprawdzac CRC i numerowac po `seq`.

## JPEG / stop-and-wait

`0x440` META: `[1,1,id_low,id_high, jpeg_size uint32LE]`.

`0x441` DATA: `[sequence uint16LE, up to 6 bytes JPEG]` (ostatnia ramka uzupelniona zerami; rozmiar rzeczywisty wynika z META). Jednocześnie wysyłany jest najwyżej jeden niepotwierdzony fragment. 

`0x443` END: `[1,1,id_low,id_high,jpeg_size uint32LE]`.

`0x442` ACK z ESP32: `[1, kind, seq16LE, status,0,0,0]` (DLC>=5), gdzie kind=0 META, 1 DATA, 3 END; status=0 poprawnie odebrane. ACK META przekazuje `next_seq`, więc STM wznawia od stanu gatewaya także po restarcie. STM retransmituje po 750ms, max 8 razy. Plik bez znacznika `.OK` pozostaje w trwałej kolejce microSD.

**Ograniczenia protokolu v1:** photo_id ma 16 bitow w metadanych, rozmiar JPEG max 393210B (obecnie camera parser max262144B). Brak kryptografii, autoryzacji komend i bezpiecznego zdalnego resetu. Do badań stanowiskowych, nie do lotu.
