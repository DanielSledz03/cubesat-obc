# Experimental evidence

[Run register (CSV)](register.csv) · [Firmware variants](firmware-variants/README.md)

| Study | Evidence and procedure |
| --- | --- |
| T01 cold boot, EEPROM and watchdog | [Boot and storage diagnostics](procedures/boot-storage.md) |
| T02 sensor acquisition, SD logging and requested SAFE transition | [Telemetry](procedures/telemetry.md) |
| T03/T08 imaging, storage, transport and timing | [Imaging](procedures/imaging.md) |
| CAN 500 kbit/s and 1 Mbit/s, SDMMC performance | [Benchmarks](procedures/benchmarks.md) |
| T07 power, subcomponents, BENCH, SAFE, imaging, autonomy | [Power](procedures/power.md) |
| Five-minute and six-hour orbit simulation | [Autonomy](procedures/autonomy.md) |

**PASS** denotes observed acceptance for the stated run. **FAIL** denotes a failed acceptance criterion or an explicit runner diagnostic failure. **PARTIAL** denotes incomplete acquisition, a mixed result, or a measurement that verifies a strict subset of the study. **UNVERIFIED** denotes inadequate provenance or missing acceptance evidence. Original runner statuses are kept in the source files and separate register columns.

Raw data are retained under the recorded run identifiers. Generated plots, phase summaries and cross-run comparisons remain identifiable by their filenames or subdirectories. Trial media, duplicate and extra serial records, intermediate runs, and original packaging are retained locally under the corresponding experiment identifiers.
