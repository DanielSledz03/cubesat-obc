# Experiment source variants

The baseline is the local Mission v2 snapshot. The patches preserve application and bench-code changes from corresponding experiment folders. They retain the same nominal vendor build tree and omit historical IDE caches, generated binaries and host-private documents. The local archive stores the independent original firmware and recorder trees.

| Patch | Components and evidence |
| --- | --- |
| [cold-boot-t01](cold-boot-t01.patch) | EEPROM diagnostic and readiness handling, gateway and cold-boot controls. Represents the surviving post-fix snapshot. |
| [telemetry-t02](telemetry-t02.patch) | T01-derived firmware and telemetry experiment UI/data collection. |
| [imaging-t03](imaging-t03.patch) | T03 manual imaging experiment and ground controls. |
| [imaging-t08](imaging-t08.patch) | T03/T08 timing and high-rate telemetry, including the dedicated camera source. |
| [autonomy-audit](autonomy-audit.patch) | Later integrated autonomy source. Includes the indexed SD photo path and CLI-era journal and transfer support. |
| [power-t07](power-t07.patch) | INA226 gateway, T07 STM32 markers and PC-side test application. |

Copy the repository to a disposable directory. From its root, choose **one** patch:

```sh
git apply --check testing/firmware-variants/autonomy-audit.patch
git apply testing/firmware-variants/autonomy-audit.patch
make -C firmware/stm32-obc -j4
```

ESP32 and ground-station build steps are in the [firmware guide](../../firmware/README.md) and [ground-station setup](../../software/ground-station/SETUP.md). The source selection reflects the experiment’s local project and code features. Exact flashed image hashes are unavailable for the hardware runs. Earlier failures and pre-fix data are kept independently.
