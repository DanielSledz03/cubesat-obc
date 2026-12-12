# Standalone microSD diagnostic

This diagnostic builds both 1-bit and 4-bit variants for STM32L452RCT6. It starts the card, reads sector 0, mounts FAT32 and writes then verifies `SD_TEST.TXT`. Use a spare card with a backup. The program leaves the SD supply enabled after the one-time test.

From the repository root:

```sh
make -C testing/storage/sd-standalone -j4
```

The project's `Drivers` link points to a byte-identical copy in the nominal STM32 project. On checkouts without symbolic-link support, replace that link with a copy of `firmware/stm32-obc/Drivers` before building. The local archive retains the fully independent original diagnostic tree. See the [original diagnostic instructions](README_PL.md) and [storage evidence](../../procedures/boot-storage.md).
