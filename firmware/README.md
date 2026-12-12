# Firmware

| Project | Toolchain | Board and function |
| --- | --- | --- |
| [STM32 OBC](stm32-obc) | STM32CubeIDE/CubeMX or GNU Arm Embedded with GNU Make | STM32L452RCT6, Mission v2 nominal |
| [Camera](esp32-camera) | PlatformIO, espressif32 8.0.0, Arduino framework | ESP32-S3, JPEG over UART |
| [CAN gateway](esp32-can-gateway) | PlatformIO, espressif32 8.0.0, Arduino framework | AZ-Delivery ESP32-WROOM-32, TWAI, USB and bench relay |

## Build

From the repository root:

```sh
make -C firmware/stm32-obc -j4
pio run -d firmware/esp32-camera -e obc_camera_uart
pio run -d firmware/esp32-can-gateway -e az-delivery-921600
```

The STM32 Makefile uses the original CubeIDE startup file and flash linker script. It emits ELF, HEX and BIN under `firmware/stm32-obc/build/`. For a managed IDE build, use **File → Import → Existing Projects into Workspace**, selecting `firmware/stm32-obc/STM32CubeIDE`. The project links to its sibling Core, Drivers and Middlewares. Open [SilesiaSat1_OBC.ioc](stm32-obc/SilesiaSat1_OBC.ioc) in CubeMX to inspect pin and peripheral assignments. Regeneration can replace local patches, including FatFs integration.

## Program the laboratory devices

Confirm the bench wiring and selected source profile before connecting a programmer. With the STM32 powered and its ST-LINK SWD connection verified:

```sh
openocd -f interface/stlink.cfg -f target/stm32l4x.cfg \
  -c "program firmware/stm32-obc/build/SilesiaSat1_OBC.elf verify reset exit"
```

In CubeIDE, use an STM32 Cortex-M target and ST-LINK over SWD. The HEX can also be loaded through STM32CubeProgrammer.

With the ground station and serial monitor closed, identify the individual ESP32 serial port and specify it explicitly:

```sh
pio device list
pio run -d firmware/esp32-can-gateway -e az-delivery-921600 -t upload --upload-port PORT
pio run -d firmware/esp32-camera -e obc_camera_uart -t upload --upload-port CAMERA_PORT
```

The onboard ESP32-S3 and external ESP32 gateway are separate devices. Restrict changes to the chosen experiment’s target. The Mission v2 integration and the endurance reports identify the camera firmware as unchanged. The retained source is the corresponding local candidate.

## Experiment versions

The [patches](../testing/firmware-variants/README.md) map experiment-specific application sources onto the nominal repository. Use a disposable checkout for each variant and keep the three related components together. The complete historical snapshots and recorded run identifiers are also retained in the local archive.

Host checks for nominal STM32 use `bash tests/run.sh` from its project folder. The endurance patch adds camera-timing and transfer-recovery tests. See [verification](../documentation/verification.md) for what built and ran during archival.
