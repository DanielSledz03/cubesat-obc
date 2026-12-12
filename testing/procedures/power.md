# T07 power characterization

**Objective.** Measure the complete OBC at the bench supply point across boot, baseline, peripheral operations, BENCH, SAFE, imaging and autonomous states.

**Configuration.** Apply the [power-t07 source variant](../firmware-variants/README.md). Place the INA226 shunt upstream of the OBC feeds and attach it to the ESP32 gateway I²C. The recorded design uses a 0.1 Ω shunt, 25 µA/bit current scale and a target of 200 readings/s. The validated test harness checks INA226 identity and readback and records sampling gaps. Verify current offset and reference instrument response before new measurements.

**Procedure.** Set up the [bench](../../hardware/test-bench/README.md), open the T07 UI and verify the meter bridge reports ready. Run T07.1 through T07.7, three trials each, preserving the raw samples, markers and failed runs. Run T07.8 as the comparison over the selected 21 trials. To use the CLI from the patched ground-station directory, set `PYTHONPATH` to that directory, then run `python PATH_TO_RUNNER/run_t07.py --port PORT --output NEW_RESULTS`. The runner accepts `--analyze` against a copy of a compatible series.

[Runner](../scripts/power-t07/run_t07.py) · [Selected results and samples](../results/power-t07) · [Original attempts](../results/power-t07-original) · [Mean power plot](../results/power-t07/T07_mean_power.svg)

| Scenario | Valid trials | Mean power |
| --- | ---: | ---: |
| T07.1 Boot | 3 | 540.4 mW |
| T07.2 Baseline workload | 3 | 423.4 mW |
| T07.3 Peripheral activity | 3 | 516.6 mW |
| T07.4 BENCH | 3 | 120.0 mW |
| T07.5 SAFE | 3 | 181.3 mW |
| T07.6 Imaging | 3 | 191.6 mW |
| T07.7 AUTONOMOUS | 3 | 153.6 mW |

The curated series met the runner’s sampling and scenario checks. Earlier T07.3 attempts failed with `not_ready`, a SAFE series failed to confirm a BENCH transition, and an autonomous series lacked five orbit reports. All three scenarios were repeated. The selected T07.2 run has a post-measurement profile acknowledgement issue recorded by its source manifest.

Energy integrates measured intervals subject to the gap threshold. The autonomous runs averaged 69.18 J over approximately five 90-second cycles. Physical wiring, supply sag, current-sense calibration, limited sampling bandwidth and nonzero apparent off-state draw constrain interpretation. Differences between scenario means are whole-bench measurements over different phases and durations.
