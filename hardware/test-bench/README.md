# Laboratory test bench

The physical bench mounts the OBC, OV2640 camera, relay module, breakout/breadboard and external ESP32 on a 3D-printed fixture. The ESP32-WROOM-32 uses an SN65HVD230 breakout for CAN and its USB serial interface to the computer. Relay channels switch the OBC and camera rails independently. Fixture development models are in the local archive. The installed model revision is unverified.

![Physical OBC bench and camera connection](../../media/photographs/test-bench.jpg)

1. With power and USB disconnected, fit a known-good FAT32 microSD and seat the OV2640 FPC using the verified orientation of the reworked board.
2. Connect CAN H/L and common ground. Use 120 Ω at both ends of the two-node bus, through the OBC JP3 and breakout termination. Inspect the project schematic and Stackbus pinout before applying bench power.
3. Wire the separately switched OBC and camera 3.3 V feeds to the bench relay contacts. Supply the verified relay module coil at its own rated voltage. Start with the camera rail off, then check OBC heartbeat, sensor frames and SD readiness.
4. Connect the gateway’s USB to the computer and select the serial profile. Gateway GPIO14 commands camera power; GPIO27 controls the OBC relay in the bench build. A GPIO acknowledgement shows relay intent. Use an independent meter when validating actual rail state.
5. For [T07](../../testing/procedures/power.md), place its INA226 shunt upstream of the OBC feeds and reproduce the documented load and sampling profile.

Use SAFE and confirm `sd_ready=false` before removing the microSD. Archive the ground-station logs and SD exports together with the run configuration and actual flashed build identifiers.
