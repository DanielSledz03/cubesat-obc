#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
cc -std=c11 -Wall -Wextra -Werror -ICore/Inc \
 tests/test_mission.c Core/Src/obc_mission.c -o /tmp/silesiasat_mission_test
/tmp/silesiasat_mission_test
rm -f /tmp/silesiasat_mission_test
