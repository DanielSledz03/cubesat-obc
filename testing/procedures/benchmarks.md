# CAN and SDMMC performance

## CAN at 500 kbit/s and 1 Mbit/s

**Objective and setup.** Measure delivered application frames and heartbeat continuity under stepped and sustained workloads on the two-node STM32–ESP32 bench. Use the [benchmark sources](../benchmarks/04_KOD_I_KONFIGURACJA/CAN) with the matching bit rate on both ends and the gateway’s Python recorder. Check the original [campaign analysis](../benchmarks/01_CAN/03_POROWNANIE_500kbit_vs_1Mbit/ANALIZA_i_UWAGI.md) for phase definitions.

**Procedure.** Build the dedicated STM32 benchmark and ESP32 sketch, verify a correctly terminated bus, run `can_bench.py --port PORT --quick`, and then the 15-minute default configuration. Preserve the plan, samples and counters. Regenerate plots from a copy with `--plot-only`.

**Evidence.** [500 kbit/s](../benchmarks/01_CAN/02_500kbit_20261121_135725/oryginalne_dane) and [1 Mbit/s](../benchmarks/01_CAN/01_1Mbit_20261121_132122/oryginalne_dane) recorded about 4,178 and 8,393 frames/s in their sustained maximum phases. App-level observations are **PARTIAL** for broader CAN performance because each rate has one physical run and bus occupancy was not independently instrumented.

[Throughput comparison](../benchmarks/01_CAN/03_POROWNANIE_500kbit_vs_1Mbit/02_CAN_500k_vs_1M_porownanie.svg)

## SDMMC and FatFs

**Objective and setup.** Benchmark file operations on the STM32 and one FAT32 microSD, using the [base integration and optimized hot path](../benchmarks/04_KOD_I_KONFIGURACJA/SDMMC) and the dedicated CAN-to-PC recorder.

**Procedure.** Integrate the test in a disposable copy using the archived base instructions and inspect the optimization script before applying it. Prepare a spare card with sufficient free space. Run `sd_bench.py --port PORT --quick` before the default 15-minute sequence. Keep the samples and error counters for sequential write, read/verify, small files, mixed operations and final verification.

**Evidence.** The [original run](../benchmarks/02_SDMMC/01_15min_20261121_155430/oryginalne_dane) completed with 897 samples, zero reported errors and zero verification errors. Mean sequential write was 0.9004 MiB/s, read/verify 0.9213 MiB/s and small-file rate 0.0400 MiB/s. The reported worst operation was 83 ms. Status **PASS** for this configuration. The rates include FatFs, data comparison and metadata costs. The 1-second sampled maximum is unsuitable for a file-operation latency percentile.

[Performance and latency plot](../benchmarks/02_SDMMC/01_15min_20261121_155430/analiza_techniczna/SDMMC_15min_wydajnosc_i_opoznienia.svg)

## Earlier diagnostics and failures

The [earlier CAN logs](../benchmarks/early-runs/can) preserve plan-only, short and interrupted trials, including a recorded command timeout. The documented revisions addressed a host cleanup failure and an unsigned tick-underflow path in the STM32 command watchdog. The [earlier SDMMC logs](../benchmarks/early-runs/sdmmc) include missing START ACK, rejected START with FatFs result 1, an interrupted attempt, and four successful short sequences. The optimized full run used the v1.2 hot path after the setup corrections. The [original change chronology](../benchmarks/method-notes/CHRONOLOGIA_I_POPRAWKI.md) retains the development sequence.
