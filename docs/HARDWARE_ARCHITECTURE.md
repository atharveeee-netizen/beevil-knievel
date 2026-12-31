# How the parts fit together

```
node in the hive                          gateway
TMP117  brood temperature  --I2C--+       RAK4631 receiver --USB--> Raspberry Pi 3B+
SHTC3   humidity           --I2C--+                                  lora_receiver.py
DS18B20 frame probes    --1-Wire--+       (or Waveshare HAT           server.py + SQLite
PDM microphone (optional) --PDM---+        --UART, unproven)
              RAK4631 --- LoRa 865.0625 MHz, SF7, 36 bytes ---^
```

- The node reads the sensors, runs the cooling alarm, packs one 36-byte frame and sends it. In the
  `field` build it does so every five minutes with a random offset and sleeps in between.
- The receiver adds a checksum and the signal strength and passes the frame to the Pi.
- The Pi checks, stores and serves the readings. It needs a sender key in live mode.
- CO2, gas, weight, light and tilt have places in the frame but no driver. They are sent as missing.

| Part | State |
|---|---|
| Node and receiver firmware | Compile for the RAK4631. Never run on a board |
| Cooling alarm, frame, sensor conversions, sound features | Same code tested on a PC |
| Gateway software | Tested with simulated frames |
| Radio link, power use, sensors in a hive | Not tested |

Settings shared by all parts are in `spec/beevil_spec.yaml`.
