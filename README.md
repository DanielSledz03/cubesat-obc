# SilesiaSat-1 OBC

SilesiaSat-1 OBC is the on-board computer of a 1U CubeSat laboratory demonstrator. The custom four-layer PCB combines an STM32L452RCT6 for mission control and an ESP32-S3 for imaging. It acquires telemetry, stores JPEGs and logs, and transfers data to a local ground station over Classical CAN. The system is a **non-flight laboratory demonstrator**.

<p align="center">
  <img src="media/photographs/bare-obc-pcb.jpeg" alt="Unpopulated SilesiaSat-1 OBC HW REV 1.0 printed circuit board" width="520">
  <br>
  <em>Fabricated OBC PCB (HW REV 1.0) before component assembly.</em>
</p>

![SilesiaSat-1 OBC mounted on its physical laboratory fixture, alongside the breadboard and relay module](media/photographs/test-bench.jpg)

## System architecture

```mermaid
flowchart LR
    subgraph PCB["OBC PCB · HW REV 1.0"]
        STM["STM32L452RCT6 · mission scheduler"]
        CAM["ESP32-S3 · JPEG capture"]
        OV["OV2640"]
        MEM["microSD · SDMMC / FAT32"]
        SENS["ASM330LHH · EEPROM · two NTCs"]
        WDG["TPS3430 window watchdog"]
        OV <-->|DVP / SCCB| CAM
        CAM <-->|UART| STM
        STM --> MEM
        STM <--> SENS
        WDG <-->|WDI / reset| STM
    end
    STM <-->|Classical CAN| GW["ESP32-WROOM-32 · CAN/USB gateway"]
    GW --> RELAY["Bench relay · camera power"]
    RELAY --> CAM
    GW <-->|USB serial · JSON Lines| GS["Python ground station · browser UI"]
```

| Area | Design |
| --- | --- |
| Main controller | STM32L452RCT6, with SWD and a service UART |
| Imaging | ESP32-S3-WROOM-1-N8R8, OV2640 in the measured setup, 115200 bit/s STM32–camera UART |
| Data storage | 4-bit SDMMC and FatFs on microSD, M24256E 32 KiB EEPROM on I²C |
| Telemetry | ASM330LHH accelerometer and gyroscope, two NTC channels, health and state frames |
| Supervision | TPS3430 external window watchdog and firmware checks for storage, camera readiness and transfer timeouts |
| Bench links | OBC CAN via TCAN3413, 500 kbit/s integrated profile, USB serial at 921600 bit/s in the high-speed profile |
| Power | Separately switched OBC and imaging rails, with a bench relay controlled by the external gateway |

**BENCH** supports operator-led diagnostics. **AUTONOMOUS** runs a 90-second simulated orbit with a 20-second contact window and a nominal image trigger at second 45. **SAFE** inhibits imaging and supports controlled microSD shutdown. Mode behavior and diagnostic logging vary by experiment firmware.

## Results from the physical bench

| Experiment | Recorded result |
| --- | --- |
| Cold boot | 5/5 initializations passed after the EEPROM write-cycle handling change. Initial and diagnostic boots recorded repeated EEPROM failures. |
| Telemetry | 832 received sensor messages in T02. The test exercised both thermistor channels and six-axis IMU data, including a confirmed SAFE unmount event. |
| Imaging | Five complete T08 cycles averaged **8.082 s** for **16,447 B** JPEGs. The STM32-to-gateway CAN stage averaged **2.937 s** with zero counted retries in those five cycles. |
| CAN and SDMMC | The two-node benchmark recorded about **4.18 kframes/s** at 500 kbit/s and **8.39 kframes/s** at 1 Mbit/s during sustained maximum load. The SDMMC benchmark measured **0.9004 MiB/s** sequential write and **0.0400 MiB/s** for small-file operations. |
| Power | Three valid runs per T07 scenario. The autonomous scenario averaged **153.6 mW** at the instrumented bench supply point. |
| Six-hour autonomy | The repeat completed **240 cycles**, logged **21,600/21,600** telemetry samples and delivered **240/240** decodable JPEGs. Diagnostic verdict remained **FAIL** due to CAN events. The initial run saved 145 images and received 20,933 samples. |

[Experiment register and procedures](testing/README.md) · [Autonomy evidence](testing/procedures/autonomy.md) · [Power results](testing/procedures/power.md)

The assembled prototype needed an FPC connector orientation rework. EEPROM write-cycle timing affected cold-boot readiness. During the first endurance run, repetitive directory scans grew expensive as the microSD filled. Indexing the photo directory once at mount and maintaining in-memory pointers restored the measured acquisition and delivery counts in the repeat. CAN warnings remained observable.

## Build and run

1. Open the [KiCad project](hardware/obc/kicad/obc_cubesat.kicad_pro) and review the [hardware notes](hardware/obc/README.md) before wiring the [bench](hardware/test-bench/README.md).
2. Build the [STM32 and ESP32 projects](firmware/README.md) and choose the source snapshot that matches the experiment. Programming is described there.
3. Start the [ground station](software/ground-station/SETUP.md), connect to the gateway’s serial port, and confirm heartbeat, BENCH mode, and microSD readiness.
4. Follow the [experiment procedures](testing/README.md). Preserve original output before analysis.

| Directory | Contents |
| --- | --- |
| [hardware](hardware/obc/README.md) | Editable PCB and schematic, local libraries, BOM, fabrication exports, and bench wiring |
| [firmware](firmware/README.md) | STM32CubeIDE/CubeMX project and two PlatformIO applications |
| [software](software/ground-station/SETUP.md) | Python ground station, browser UI, and software tests |
| [protocol](protocol/README.md) | CAN, camera UART, and USB/JSONL interface notes |
| [testing](testing/README.md) | Run register, datasets, analysis, test source variants, and reproduction procedures |
| [documentation](documentation/verification.md) | Verification results, provenance limits, and third-party notices |

The lab campaign used a wired CAN link, bench-supplied power, and a simulated orbital schedule. It does not establish environmental qualification, flight reliability, or operation during all combinations of subsystem load. Follow-on engineering would incorporate the FPC change into the PCB, investigate endurance CAN warnings, and timestamp independent power and bus measurements.

[Change history](CHANGELOG.md) · [Third-party notices](documentation/third-party.md)

## SilesiaSat-1 subsystem repositories

| Subsystem | Scope |
| --- | --- |
| [EPS](https://github.com/DanielSledz03/cubesat-eps) | Battery charging and protection, regulation, and switched power distribution |
| [COMMS](https://github.com/DanielSledz03/cubesat-comms) | STM32-based LoRa communications card with CAN and flash buffering |
| [Solar PCB](https://github.com/DanielSledz03/cubesat-solar-pcb) | Solar power conversion, sensing and CAN interface |

[Subsystem interfaces and connector differences](documentation/system-interfaces.md)
