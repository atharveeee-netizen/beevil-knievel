# Hardware

No node has been in a hive, and no measurement from a node is recorded in this repository.
The only hardware evidence is one photograph of the gateway.

## Parts and cost

[`bom.csv`](bom.csv) is the one parts list. Run `python scripts/bom_total.py` for the totals:
**INR 5,010 for the five node parts with a recorded price.** The TMP117, battery, antenna and
enclosure are not priced yet, so the full cost per node is higher. Earlier figures of USD 21 and
USD 64.54 belong to an older custom board and to a proposal whose rupee and dollar values did not
agree. Do not use them.

## Two parts that may not work as bought

**INMP441 microphone.** The nRF52840 can clock 8, 16 or 24 bit I2S slots
(`I2S_CONFIG_SWIDTH` in Nordic's header), so it produces at most 48 clocks per frame. Users
report that this family of microphones needs 64
([Nordic forum](https://devzone.nordicsemi.com/f/nordic-q-a/24589/configuring-i2s-for-ics43434)).
Check the data sheet before wiring it. The firmware uses the chip's PDM input instead, which
needs a PDM microphone. Sound is optional: in the study in `paper_q1`, it added nothing certain
to temperature and humidity.

**Waveshare HAT (Ebyte E22-900T22S).** Its own firmware sits between the radio and the serial
port, and nothing shows that it accepts packets from a plain SX1262. The safe route is a second
RAK4631 on the gateway's USB port running `firmware/receiver/`, because both ends then use the
same chip and code. Test one link before buying more.

## Pins (RAK4631, pin N is GPIO N)

| Signal | Pin |
|---|---|
| I2C data, clock (TMP117 0x48, SHTC3 0x70) | P0.13, P0.14 |
| DS18B20 data, with 4.7 kOhm to 3.3 V | P0.04 (WB_IO4) |
| Sensor supply switch | P1.02 (WB_IO2) |
| Battery voltage | P0.05 |
| LEDs | P1.03, P1.04 |
| PDM microphone data, clock (optional) | the core's `PIN_PDM_DIN`, `PIN_PDM_CLK`: set them for your module |

`enclosure/` holds a printable case. It has not been tested for water, heat or bees.
