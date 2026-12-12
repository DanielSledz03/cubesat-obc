# Autonomous mission and endurance

**Objective.** Sustain the contact window, health sampling, imaging, SD persistence, and resumed JPEG delivery through simulated orbits on the physical bench.

**Configuration.** The five-minute and six-hour exports report OBC `1.0.0`, gateway `Mission-2.1-autonomous-audit` and an unchanged camera with unknown version. The [autonomy-audit variant](../firmware-variants/README.md) contains the indexed SD path and the matching runner-era features. The initial six-hour build’s exact flashed image was not recovered. The 90-second model uses 20 seconds of contact, 1 Hz health sampling, a nominal capture at second 45, up to 8 application retries and a drain allowance of 2 orbits.

**Procedure.** Apply the variant and compile the OBC and gateway. Prepare the laboratory setup and a spare FAT32 card. With other serial software closed, install [recorder dependencies](../autonomous/requirements-autonomous.txt) in a Python environment, then launch the recorder from its directory:

```sh
python run_autonomous_test.py --port PORT --duration 5m --output results
python run_autonomous_test.py --port PORT --duration 6h --output results
python analyze_autonomous_test.py results/RUN_ID --format svg
```

Use a fresh output directory for each run. Wait for the queue drain. Copy the recorder directory and retain any recoverable card journal before offline analysis. The [original runner guide](../autonomous/AUTONOMOUS_TEST.md) describes resuming, releasing and SD journal replay.

| Run (UTC) | Verdict | Recorded outcome |
| --- | --- | --- |
| [2026-12-02 five minutes](../datasets/autonomous/52296389-54ce-4b2e-8d77-059b91680c48) | PASS | 300/300 samples, 3/3 decodable JPEGs, no counted restart. |
| [2026-12-02/03 six hours, initial](../datasets/autonomous/6b40aecd-18b8-456e-b500-9f508eb310ec) | FAIL | 240 cycles, 20,933/21,600 samples, 145/240 saved and delivered JPEGs, 667 missing samples. |
| [2026-12-03/04 six hours, after indexing](../datasets/autonomous/d467010b-baf5-4802-8e0f-60269fd7f8c4) | PARTIAL | Functional targets met, with 240/240 decodable JPEGs, 21,600/21,600 samples and zero counted restarts or journal loss. Runner verdict FAIL, with CAN warning and 25 additional gateway bus errors. The last delivery completed in the drain window. |

[Time from JPEG header to SD file open](../../media/plots/czas_przygotowania_JPEG.svg) · [Missed tasks over time](../../media/plots/03_narastanie_niezrealizowanych_zadan.svg)

The initial run showed growing SD filename allocation delays. The corrected firmware builds a directory index at mount and advances in-memory hints for photo IDs and pending transmission. The thesis analysis reports worst header-to-open latency dropping from 5023 ms to 449 ms. Distinct test outcomes demonstrate functional recovery after the change. The repeat’s CAN warning and retry logs remain part of the evidence. The test exercised a laboratory model and provides no flight-reliability estimate.

Offline replay with the intact JPEGs reproduced the original PASS / FAIL / FAIL verdict sequence. JPEGs that show private bench surroundings are kept in the local archive. Restore the corresponding original `photos/` into a disposable run copy before using the recorder analysis to verify files against `received.csv`. The published CSVs preserve the original recorded receipts, CRCs and hashes.

The separate [software-only tests](../autonomous/tests_autonomous) exercise CRC, resume, ledger reconstruction, and analysis. Physical power-loss recovery and automatic SAFE fault coverage require independent fault-injection evidence.
