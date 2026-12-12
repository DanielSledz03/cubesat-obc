# Verification and evidence limits

## Fresh software checks on archival copies

| Check | Result |
| --- | --- |
| Nominal STM32 / GNU Arm 15.3.1 | Built and linked, text 74,708 B, data 96 B, bss 8,400 B |
| Indexed autonomy STM32 source variant | Built and linked, text 86,628 B, data 136 B, bss 42,136 B |
| T07 STM32 source variant | Built and linked, text 74,304 B, data 104 B, bss 14,576 B |
| Nominal camera and CAN gateway | PlatformIO 8.0.0 platform, build and link succeeded for each target |
| Autonomy and T07 ESP32 gateway variants | Both built and linked with the 921600 profile |
| STM32 host checks on the autonomy variant | 1,000 schedule cycles, 300 camera timing cycles, CRC/pause/resume and delivery ACK tests passed |
| Ground-station unit tests | 7 nominal, 10 autonomy variant and 15 T07 variant passed |
| Autonomous Python host tests | 10 passed, using the existing recorder Python environment |
| Standalone SD diagnostic | Both 1-bit and 4-bit STM32 images built from the shared driver tree |
| Experimental patches | Six source patches applied in dry-run to their shared nominal baseline |
| KiCad 10.0.6 | Loaded and exported. DRC had 6 library-footprint mismatch warnings and 0 unconnected items. ERC reported 8 errors and 16 warnings. |

The Arm builds produce new local verification binaries. Their toolchain and outputs are recorded for reproducibility. Exact binaries for the historical physical trials were not matched. The portable Makefile uses the original CubeIDE syscall sources and linker script. The builds and host tests ran without flashing or connecting to physical targets.

The ERC errors consist of seven pin-to-pin electrical type findings and one dangling wire. DRC footprint differences and symbol mismatches should be inspected with the original component library provenance. The schematic and physical FPC rework are documented separately in [hardware notes](../hardware/obc/README.md).

## Evidence discrepancies

- The PCB photo and layout state HW REV 1.0; the firmware map names a REV A schematic. Neither establishes the exact Gerber ZIP used to order the board.
- T02 host data and SAFE acknowledgement are available. The retained material lacks a paired original SD log for independent record-by-record cross-check.
- T08 trial-column mean is 8.082 s. The thesis summary reports 8.087 s for its end-to-end calculation.
- The six-hour repeat recovered complete acquisition and delivery while the recorder’s overall verdict remained FAIL on CAN diagnostics.
- The six-hour runs and the T07 campaign use distinct firmware snapshots. Common protocol labels do not establish binary equivalence.
- The enclosure/fixture development revisions show the design progression. The fitted mechanical revision and redistribution rights for vendor CAD remain open.
