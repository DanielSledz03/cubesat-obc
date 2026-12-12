#!/bin/sh
set -eu

cd "$(dirname "$0")/.."
openocd -f interface/stlink.cfg -f target/stm32l4x.cfg \
  -c "adapter speed 1000; init; reset halt; program build/4bit/SD_Standalone_Test_4bit.elf verify; reset run; shutdown"
