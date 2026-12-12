# T02 sensor telemetry and microSD

**Objective.** Exercise periodic NTC and IMU acquisition, CAN delivery and log storage. Check intentional SAFE entry and SD unmount.

**Configuration.** T01-derived STM32/gateway, T02 recorder, OBC in BENCH, camera off, working FAT32 microSD, CAN at 500 kbit/s. See [T02 firmware variant](../firmware-variants/README.md).

**Procedure.** In the hardware-connected T02 UI, confirm SD ready and camera disarmed. Acquire at least 60 seconds each with the fixture still, with manual reorientation, and with one NTC gently warmed. Export the session before sending SAFE. Wait for the acknowledged SAFE mode and unmounted card, then copy `S1LOG.CSV` and compare records by sensor and sequence. Keep raw CSV and JSONL before plotting.

[Run 2026-11-29 13:55:36](../datasets/telemetry/T02_20261129_135536) contains 832 telemetry messages and 11 events, including the three stage pairs, SAFE request/response and `MICROSD_SAFE`. The thesis reports a match of 1,664 measured values. The host capture and events can be checked directly. The paired original SD log was not located, so the independently verifiable verdict is **PARTIAL**.

Plots show [NTC temperatures](../../media/plots/T02_temperatury.svg), [acceleration](../../media/plots/T02_akcelerometr.svg) and [angular rate](../../media/plots/T02_zyroskop.svg). This was a functional stimulus test. It provides limited evidence about absolute calibration or timing at the sensor, because host timestamps and sequence numbers carry most of the available timing evidence.
