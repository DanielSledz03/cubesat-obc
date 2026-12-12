# Interfaces and protocol

The nominal firmware defines the wire contract in [obc_protocol.h](../firmware/stm32-obc/Core/Inc/obc_protocol.h). The legacy [STM32 CAN specification](../firmware/stm32-obc/PROTOKOL_CAN.md) and [gateway-to-host reference](../software/ground-station/PROTOKOL.md) give the field layouts. Match the reference to the firmware snapshot.

| Traffic | Classical CAN identifiers |
| --- | --- |
| Heartbeat | `0x100` |
| NTC, accelerometer, gyroscope and IMU status | `0x110`–`0x111`, `0x120`–`0x122` |
| Status, events, mission time, camera diagnostics, photo state | `0x130`–`0x134` |
| User command and response | `0x400`, `0x401` |
| Camera relay request and acknowledgement | `0x410`, `0x411` |
| Log fragments | `0x430` |
| JPEG metadata, data, acknowledgement and end | `0x440`–`0x443` |

The data frame carries a 16-bit sequence counter and up to six JPEG bytes. The base high-speed profile uses stop-and-wait ACKs with a 750 ms timeout and eight retries. On losing the contact window, the transmitter pauses and uses the next accepted sequence when resuming. Camera UART uses 115200 bit/s and exchanges image bytes and CRC with the STM32. Separately, gateway USB serial carries JSON Lines at 921600 bit/s in the high-speed profile.

The autonomy audit variant adds a test profile, journal replay, and diagnostic frame handling. The T07 variant adds `0x135` operation markers and T07-specific opcodes for synthetic peripheral/measurement workloads. These variant contracts are in the [source deltas](../testing/firmware-variants/README.md).
