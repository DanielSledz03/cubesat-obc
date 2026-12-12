#!/bin/sh
set -eu

cd "$(dirname "$0")/.."

variant="${1:-4bit}"
case "$variant" in
  4bit|1bit) ;;
  *) echo "usage: $0 [4bit|1bit]" >&2; exit 2 ;;
esac

elf="build/$variant/SD_Standalone_Test_${variant}.elf"
test -f "$elf"
address="$(arm-none-eabi-nm -n "$elf" | awk '$3 == "sd_test_diag" { print "0x" $1; exit }')"
test -n "$address"

echo "sd_test_diag: $address (20 x uint32_t)"
openocd -f interface/stlink.cfg -f target/stm32l4x.cfg \
  -c "adapter speed 1000; init; halt; mdw $address 20; resume; shutdown"
