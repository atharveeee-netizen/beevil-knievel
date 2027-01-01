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
- It reports a cooling or cold nest. It has not been shown to detect queen loss, and since January 2027
  neither the frame nor the gateway says "queenless".
- On real MSPB temperatures it raised 0.5 alarms per hive in 30 days without added cooling. Some may
  be real events. The added cooling was artificial.
- It needs a sensor in the brood nest. A small drift of less than 0.5 degrees C is ignored. Without a
  TMP117 it uses the warmest DS18B20 probe. The simulation used neither sensor.
- It is slow on purpose: a fall from 35 to 28 degrees C takes about 28 minutes to report. The demo build
  shows it in about 30 seconds by running the clock 60 times faster. It is for the bench only.

## Gateway
- Its alerts are limits chosen by hand. They name what was measured, never a cause. Sound raises none.
- Tests used simulated frames on a PC, not a Raspberry Pi with a radio.
- Radio frames can be signed, which stops forged and replayed frames once a key has been set on both
  sides. Without the key they are accepted unsigned. The key can be read out of a stolen node. Signing
  has been tested on a PC, and the node part has only been compiled.
- The dashboard has one shared password, sent without encryption on a plain network. Keep it on a trusted one.

## Study
- One summer, one region, 53 hives, one type of sensor, recorded by another group.
- On seven hives at a second site the temperature and humidity model fell from 0.87 to 0.66. Sound has not
  been tested at a second site.
- Temperature and humidity beat the season only while "strong" means up to 20 frames of bees. At 22 and 24
  frames the season does as well.
- Five weak colonies in each of the last two rounds. Results for one late round say little.
- Season and growth cannot be separated with one year of data.
- The comparisons were defined after models had been fitted to these data. They are exploratory.
  `paper_q1/PREREGISTRATION.md` is an earlier and wider plan. Its prediction of a 15 point gap failed.

## Simulations
Every simulated number depends on its assumptions, which each result file lists. The ANSYS runs were
solved, but the mast load was not recorded, the enclosure was modelled as a solid block, and the
antenna run is invalid.
