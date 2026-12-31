# What has not been shown

## Hardware
- **No measurements.** Power, sleep current, radio range, packet loss, timing and sensor accuracy have
  not been measured. No log from a board exists. No node has been in a hive.
- **The firmware has only been compiled.** The drivers, the radio code, sleep and the receiver have
  never run on a board. Expect faults on first use.
- **Radio.** Nothing shows that the Waveshare HAT (Ebyte E22) can receive the node's packets. Use the
  second RAK4631, and test one link first.
- **Microphone.** The INMP441 on the parts list probably cannot be clocked by this chip as wired. Sound
  needs a PDM microphone and the `field_sound` build.
- CO2, gas, weight, light and tilt have places in the frame but no driver.
- The exported model is not called by the firmware. It was trained on five bands from another
  recorder, so its output on this node would mean nothing.

## Cooling alarm
- It reports a cooling or cold nest. It has not been shown to detect queen loss, and the name of the
  flag in the frame (`QUEENLESS`) is older than that finding.
- On real MSPB temperatures it raised 0.5 alarms per hive in 30 days without added cooling. Some may
  be real events. The added cooling was artificial.
- It needs a sensor in the brood nest. A small drift of less than 0.5 degrees C is ignored.

## Gateway
- Its rules are thresholds chosen by hand. The confidence values are not probabilities.
- Tests used simulated frames on a PC, not a Raspberry Pi with a radio.
- The sender key protects the web interface for posting. Radio frames carry no signature, so a nearby
  transmitter could send false readings. Reading data needs no login. Keep it on a trusted network.

## Study
- One summer, one region, 53 hives, one type of sensor, recorded by another group.
- Five weak colonies in each of the last two rounds. Results for one late round say little.
- Season and growth cannot be separated with one year of data.
- The comparisons were defined after models had been fitted to these data. They are exploratory.
  `paper_q1/PREREGISTRATION.md` is an earlier and wider plan. Its prediction of a 15 point gap failed.

## Simulations
Every simulated number depends on its assumptions, which each result file lists. The ANSYS runs were
solved, but the mast load was not recorded, the enclosure was modelled as a solid block, and the
antenna run is invalid.
