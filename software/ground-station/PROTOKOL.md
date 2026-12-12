# SilesiaSat1 Ground Station v3 — komunikacja

Powiązanie: `cubesat_soft` Mission v2 + `az-delivery` Mission-2.0-T08.

## Warstwy

- STM32 OBC ↔ zewnętrzne ESP32: CAN 11-bit / 500 kbit/s / little-endian.
- ESP32 ↔ Mac: USB Serial 921600 8N1, po jednym JSON-ie zakończonym LF w każdej linii.
- Python ↔ przeglądarka: WebSocket `/ws` (pełna migawka stanu co 600 ms) oraz lokalne HTTP API.

## ESP32 -> Python — przykłady JSONL

```json
{"type":"capabilities","protocol":"SilesiaSat1-Mission-v2","commands":["ping","get_status","set_mode","set_blackout","take_photo","dump_logs","set_battery_mv","set_auto_photo","get_photo","arm_camera"]}
{"type":"heartbeat","version":1,"mode":1,"mode_name":"BENCH","uptime_s":13,"flags":0,"seq":13}
{"type":"ntc","sensor":"mcu","value":21.05,"adc":2229,"seq":3}
{"type":"imu","sensor":"acc","x":0.01,"y":0.02,"z":0.99,"unit":"g","seq":3}
{"type":"obc_status","mode":1,"mode_name":"BENCH","contact":true,"sd_ready":false,"eeprom_ready":true,"camera_state":0,"imu_state":1,"battery_sim_mv":3800}
{"type":"mission_time","orbit_number":3,"orbit_second":7,"contact":true,"auto_photo_enabled":true,"forced_blackout":false,"camera_active":false,"pending_photos":1}
{"type":"photo_status","status":3,"orbit_number":2,"photo_id":42}
{"type":"relay","name":"camera","on":false,"armed":false,"source":"gpio_commanded"}
{"type":"mission_event","code":2,"name":"MODE","mode":1,"value":2}
{"type":"camera_diag","stage_code":4,"stage":"BOOT_WAIT","result":0,"reason_code":0,"reason":"NONE","detail":2000}
{"type":"eeprom_record","slot":1,"valid":true,"event":2,"seq":3,"boot_count":1,"uptime_ms":1000,"payload_hex":"0000000000000000"}
{"type":"response","id":"gs-1","status":"ok","message":"PONG from OBC","op":"ping"}
```

## Komendy Python -> ESP32

```json
{"type":"command","id":"gs-1","name":"ping"}
{"type":"command","id":"gs-2","name":"set_mode","mode":"AUTONOMOUS"}
{"type":"command","id":"gs-3","name":"set_blackout","value":1}
{"type":"command","id":"gs-4","name":"set_battery_mv","value":3100}
{"type":"command","id":"gs-5","name":"get_photo","value":42}
{"type":"command","id":"gs-6","name":"arm_camera","value":1}
```

Komenda jest **oczekująca** po wysłaniu USB. ESP32 emitując `command_queued` tylko potwierdza wpis do kolejki CAN. Właściwym wynikiem jest `type=response` z identycznym `id` po `CAN 0x401` (lub odpowiedź lokalna przy `arm_camera`). Timeout domyślny po stronie ESP32 wynosi 5 s.

## Zdjęcia

```json
{"type":"photo_meta","photo_id":3,"size":12,"resumed":false,"next_seq":0}
{"type":"photo_chunk","photo_id":3,"seq":0,"offset":0,"hex":"FFD8AABBCCDD"}
{"type":"photo_chunk","photo_id":3,"seq":1,"offset":6,"hex":"EEFF0011FFD9"}
{"type":"photo_end","photo_id":3,"size":12,"chunks":2}
```

Python zapisuje tylko ciągły, kompletny ciąg o poprawnych markerach JPEG (`FF D8` i `FF D9`). CRC sprawdza OBC przed utworzeniem `.JPG`; warstwa PC sprawdza ciągłość. Powtórzone ID z identyczną zawartością nie duplikuje pliku. Zapisane obrazy i ich pomiary czasu/przepustowości są dostępne przez `/api/photos`. Limit wynosi **262144 B**.

## HTTP API

- `GET /api/ports`, `POST /api/connect`, `POST /api/disconnect`
- `GET /api/snapshot`, `GET /ws` (WebSocket)
- `POST /api/command` — nazwa i opcjonalnie `mode` lub `value`; zwraca `sent_not_confirmed`
- `GET /api/export.csv` — telemetria sesji z MacBooka
- `GET /api/eeprom.csv` — odebrane rekordy EEPROM
- `GET /api/photos/{filename}` — poprawnie odebrane JPEG
- `GET /api/photos` — metadane lokalnej galerii JPEG

Migawka zawiera także `firmware_config`, wyliczony `orbit`, potwierdzone `operations`, `camera`, `camera_history`,
`packet_counts`, `raw_frames` oraz `protocol_gaps`. `orbit.available=false` oznacza,
że stacja nie odebrała jeszcze wiarygodnej epoki cyklu AUTONOMOUS. Pole
`raw_frames` pozostaje puste z aktualnym gatewayem ESP32, ponieważ firmware v1
nie publikuje surowych ramek CAN.

ID magistrali CAN i struktury ramek znajdują się w `cubesat_soft/PROTOKOL_CAN.md` w archiwum STM32.
