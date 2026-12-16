# SilesiaSat-1 subsystem interfaces

These interfaces describe KiCad design snapshots for the SilesiaSat-1 laboratory demonstrator. The OBC bench tests used external power and an ESP32 CAN–USB gateway that emulated selected EPS and COMMS functions. The documented OBC bench results apply to that setup. See the [test bench](../hardware/test-bench/README.md).

## Power and board-level CAN

| Connection | Design intent |
| --- | --- |
| Solar PCB → EPS | Solar DC bus enters the EPS via J14. EPS can supply the solar controller via the switched `SOLAR_CTRL_3V3` rail. |
| EPS → OBC and camera | Separate switched 3.3 V rails named `OBC_3V3_SW` and `CAMERA_3V3_SW`. |
| OBC ↔ companion cards | Wired CAN is the intended inter-board link. The [bench protocol](../protocol/README.md) documents the firmware and its laboratory emulator. |
| COMMS → external link | The COMMS schematic includes a LoRa radio. Radio integration and air-link performance are unverified. |

## Solar PCB J4 and EPS J14

| Pin | Solar PCB J4 | EPS J14 |
| --- | --- | --- |
| 1–2 | `SOLAR_VBUS` | `SOLAR_BUS` |
| 3–4 | `GND` | `GND` |
| 5 | `AON_3V3` | `SOLAR_CTRL_3V3` |
| 6 | `CAN_H` | `CAN_H` |
| 7 | `CAN_L` | `CAN_L` |

The pin map comes from schematic netlists. Harness orientation and powered operation remain unverified.

## EPS and COMMS StackBus layout difference

| Signal | EPS Stackbus1 | COMMS J11 |
| --- | --- | --- |
| `OBC_3V3_SW` | 3, 4 | 7, 14 |
| `CAMERA_3V3_SW` | 13, 14 | 8, 13 |
| `CAN_H` | 17 | 15 |
| `CAN_L` | 18 | 16 |
| `COMMS_3V3_SW` | No matching output in this EPS schematic | 9, 12 |

In these drawings EPS pins 15–16 and COMMS pins 17–18 are tied to ground. Resolve the rail and CAN differences before directly stacking the cards.

## Subsystem repositories

- [EPS](https://github.com/DanielSledz03/cubesat-eps)
- [COMMS](https://github.com/DanielSledz03/cubesat-comms)
- [Solar PCB](https://github.com/DanielSledz03/cubesat-solar-pcb)
