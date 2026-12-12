# On-board computer hardware

[Editable KiCad project](kicad/obc_cubesat.kicad_pro) · [Electrical schematic PDF](schematics/obc.pdf) · [BOM](bom/obc_cubesat.csv) · [CAD render](renders/obc-top.png) · [Photographed assembly](../../media/photographs/assembled-obc.jpg)

The assembled and tested board carries **HW REV 1.0**. The project pin map calls its schematic baseline **REV A**. The board label and document label describe different artifacts. Original candidate Gerber and drill sets live in the local archive. Comparison against the two closest October 27 exports matched 7 of 11 Gerber layers after dropping creation comments; the exact file set sent for fabrication remains unverified.

The editable copy preserves routing and electrical connectivity. Its project-level symbol lookup uses a relative path, and identifying title-block and silkscreen text was removed in the portfolio copies. [Regenerated fabrication data](fabrication/cad-export) and [component positions](fabrication/positions.csv) are exports of the preserved design. Review the fabrication origin, drill grouping, assembly offsets and all footprint and assembly changes before ordering boards.

## Layout and interfaces

- Four copper layers, with an STM32 control section and an independently powered ESP32-S3 imaging section.
- STM32 CAN1 on PB12/PB13 via the TCAN3413DR. JP3 provides selectable bench termination.
- STM32 USART1 on PA9/PA10 crosses the switched-power boundary through TXU0202. The OV2640 is connected to the camera MCU through a 24-pin FPC with DVP and SCCB.
- 4-bit microSD on SDMMC1, switched by TPS22919 under PA15 control. I²C1 serves the M24256E EEPROM and ASM330LHH IMU. Two ADC inputs read the NTC dividers.
- TPS3430 window watchdog uses PA8 for WDI. The as-tested enable configuration varied with the test setup.

## As-built change

The original FPC orientation prevented camera detection. The assembled board was reworked by reversing the connector, then checked using a Wi-Fi image preview and the wired imaging application. The schematic PDF represents the design wiring. Confirm the contact side and pin order against the physical assembly before using the PCB export.

Open the project with KiCad 10 and matching standard libraries. The archived proof contains six footprint-mismatch DRC warnings and 24 ERC findings, including eight errors. Vendor 3D models are separate dependencies. See [verification](../../documentation/verification.md) and [third-party notices](../../documentation/third-party.md).
