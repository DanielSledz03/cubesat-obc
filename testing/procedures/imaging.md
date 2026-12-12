# T03 imaging and T08 timing

**Objective.** Verify the whole imaging path and compare stage timing across two bench configurations. The chain is OV2640 → onboard ESP32-S3 → STM32 → microSD → CAN gateway → USB → ground-station JPEG.

**Configuration.** Reworked HW REV 1.0 FPC, switched camera power, FAT32 SD, CAN at 500 kbit/s. Use the [T03 or T08 variant](../firmware-variants/README.md) and its matching gateway serial rate. T08 final profile uses 921600 bit/s on USB serial; the camera UART remains 115200 bit/s.

**Procedure.** In BENCH with the camera off, arm imaging in the experiment UI, dispatch a single capture, and retain the metadata, camera/UART events, storage acknowledgement, CAN retry count and receive-side file. Repeat five times in each profile. Compare the card and host JPEG hashes where both copies are available. Measure timing within each device clock domain and use the PC monotonic clock for an end-to-end span.

| Run | Status | Recorded evidence |
| --- | --- | --- |
| [14:34 first T03 series](../datasets/imaging-t03/T03_20261129_143439_395292) | PARTIAL | One complete trial and four incomplete trials. |
| [14:57 T03 series](../datasets/imaging-t03/T03_20261129_145741_566066) | PASS | Five complete trials, with camera off state reported by gateway GPIO. |
| [16:23 T08 series](../datasets/imaging-t08/T03_20261129_162322_884798) | PASS | Five complete trials, average JPEG 16,446.6 B, mean host cycle 8.082 s, mean CAN stage 2.937 s, no counted retries. |

[Cycle comparison](../../media/plots/T08_porownanie_czasu_cyklu.svg) · [Stage timing](../../media/plots/T08_czasy_operacji.svg)

The thesis reports 27.017 s before optimization and 8.087 s after optimization under its stated end-to-end calculation. The directly averaged T08 trial column gives 8.082 s. The two values are retained with their respective provenance. The relay-to-READY metric includes a programmed 2-second delay. GPIO acknowledgement and an empty UART transmit queue establish software observations at the identified boundary. Independent electrical power switching and PC receipt have their own measurement points. Several stages overlap, so their times should be interpreted individually.
