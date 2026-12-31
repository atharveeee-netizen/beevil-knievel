# Simulated bench tests

No board was available, so these replace the measurements in `paper_q1/human_tasks/` for now.
**They are not measurements.** Each file in `results/` says `NOT_TESTED` for hardware.

| Question | Method | Result | What it leaves out |
|---|---|---|---|
| Does the cooling alarm work? | The node's own code on real temperatures of 18 hives not used for tuning | 0.5 false alarms per hive in 30 days (the earlier rule: 3.1, and on for 36% of the time). A 2 degree drop is found after about 2 hours, 1 degree after 7.5 hours in 90% of cases. It never goes silent on a dead colony | Added cooling is artificial |
| How long does the sound code take? | The firmware's code compiled for the chip and emulated, with Arm's cycle table | 0.5 to 0.7 ms for one 512-point transform. 5 to 6% of the processor for continuous sound | Memory waits and interrupts |
| When does the radio lose packets? | LoRa symbols in noise | 10% loss at -125.1 dBm and 1% at -124.1 dBm for SF7. The data sheet says -124.5 dBm | Timing and frequency errors, interference |
| How far does it reach? | The same, with a path-loss model and 6 dB shadowing | 90% delivery to about 2.2 km over open ground and 1.0 km with 50 m of orchard (SF7) | Terrain, real antennas |
| What does calibration buy? | Virtual sensors within data-sheet limits | DS18B20 error (95% of readings) from 0.48 to 0.09 degrees C, TMP117 from 0.10 to 0.05 | Drift, bath errors |
| How long does the battery last? | **Calculated**, every current drawn from a range | 390 to 560 days with CO2 every 30 minutes, 180 to 240 days with CO2 every 5 minutes | Everything not measured |
| Do many nodes collide? | `paper/analysis/aloha_sim.py` | With fixed timing, 86 of 2,880 simulated node-days delivered nothing. With random offsets, none | Capture effects of a real receiver |

**Sleep current is not simulated.** A script can only return the number typed into it. The battery
figure uses 3 to 30 uA as an assumption until a board has been measured.
