# T01 cold boot, EEPROM, SD bring-up and watchdog

## T01 cold boot

**Objective.** Verify that a cold start initializes the OBC, CAN, ADC, IMU, EEPROM and microSD and begins broadcasting heartbeat and readiness without a software reset from the host.

**Configuration.** STM32 on HW REV 1.0, external ESP32 gateway, 500 kbit/s CAN, FAT32 SD and T01 experiment ground station. The surviving [T01 source variant](../firmware-variants/README.md) includes EEPROM debug flags, readback and a 6 ms interval after the EEPROM write. Exact pre-fix flashed image identity remains unverified.

**Procedure.** Launch the T01 ground station, connect to actual hardware, leave camera unarmed, and begin a trial with the OBC off. Cycle the OBC via its bench power relay, log the reset flags, first heartbeat and first ready status, and allow each trial to finish before starting the next. Repeat five times. Compare the firmware error flags with the logged EEPROM diagnostics.

| Series | Result | Observation |
| --- | --- | --- |
| [12:56](../datasets/cold-boot/T01_20261129_125631) | FAIL | Four EEPROM readiness errors and one incomplete trial. |
| [13:11](../datasets/cold-boot/T01_20261129_131109) | FAIL | Three diagnostic failures with EEPROM readiness errors. |
| [13:14](../datasets/cold-boot/T01_20261129_131424) | PASS | Five of five. Readiness from 3506 to 3544 ms on the OBC clock. |
| [13:54](../datasets/cold-boot/T01_20261129_135408) | PARTIAL | Two incomplete attempts in a five-attempt plan. |

[Timing plot](../../media/plots/T01_czasy_uruchamiania.svg) · [EEPROM diagnostic exports](../storage/eeprom)

The observed change supports write-cycle timing as the cause of the recurring initialization failure in this setup. These trials do not characterize all temperatures, power ramp rates, or repeated brownouts.

## Standalone microSD

Use the [standalone STM32 project](../storage/sd-standalone) to exercise mounting and file operations separately from mission code. Build the 1-bit and 4-bit variants and use a spare FAT32 card. Record the firmware banner, card model, UART output and contents of the resulting test file. The thesis records a successful text-file readback during bring-up. A standalone original trace with an acceptance decision was not identified. Status **UNVERIFIED** for the independently reproducible run.

## Watchdog

The TPS3430 reset was observed at first bring-up when WDI was inactive, as reported in the thesis. To repeat, monitor PA8/WDI and NRST via an oscilloscope while comparing an intentionally missing WDI waveform and the nominal service waveform, with the watchdog configuration recorded. Historical setup notes show that enablement varied across tests. The scope trace and a formal coverage series were not located. Status **UNVERIFIED** for measured watchdog timeout and reset coverage.

The EEPROM CSVs are evidence of diagnostic activity. The matched cold-boot run provides the acceptance result above. Standalone EEPROM endurance and data retention remain unverified.
