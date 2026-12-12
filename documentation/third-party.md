# Third-party notices and release review

| Component | Origin and available notice |
| --- | --- |
| ST STM32L4 HAL | The imported driver tree retains its [ST HAL license terms](../firmware/stm32-obc/Drivers/STM32L4xx_HAL_Driver/LICENSE.txt). |
| Arm CMSIS | The imported tree retains its [CMSIS terms](../firmware/stm32-obc/Drivers/CMSIS/LICENSE.txt). The [ST device package](../firmware/stm32-obc/Drivers/CMSIS/Device/ST/STM32L4xx/LICENSE.txt) has a separate notice. |
| ChaN FatFs R0.15 patch 2 | [Source header and redistribution terms](../firmware/stm32-obc/Middlewares/FatFs/ff.c) accompany the vendored code. |
| ESP32 toolchain and Arduino/Espressif camera dependencies | PlatformIO resolves them from package declarations. Preserve the package licensing and notices if distributing binaries. Third-party framework packages are external dependencies. |
| Python tooling | [Ground station](../software/ground-station/requirements.txt) and [recorder](../testing/autonomous/requirements-autonomous.txt) dependencies install separately. |
| KiCad standard and custom CAD | Standard symbols, footprints and 3D models are referenced. Review the provenance of the local custom symbol and footprint libraries, especially vendor-imported parts. Vendor-specific STEP files and enclosure candidates remain in the local archive pending review. |

The owner should choose terms for original firmware, hardware design and documentation after reviewing university, team and third-party rights. Candidate families for discussion include a permissive software license, CERN-OHL for the hardware design, and a Creative Commons license for documentation or selected media. This repository leaves that decision to the owner.
