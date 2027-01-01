# Hardware

No node has been in a hive, and no measurement from a node is recorded in this repository.
The only hardware evidence is one photograph of the gateway.

## Parts and cost

[`bom.csv`](bom.csv) is the one parts list. Run `python scripts/bom_total.py` for the totals:
**INR 6,338 per node, plus an antenna and two cable glands that still need a price.** INR 4,800 of it was
recorded when the parts were bought. The battery and the enclosure (INR 1,538) are shop prices seen on
31 December 2026, before delivery, and have not been paid. A TMP117 is optional and adds about INR 450:
without one, the alarm uses the DS18B20.

The gateway costs INR 7,900 with a second RAK4631 as receiver. Two parts that were bought are not
counted, because they will probably not be used: the INMP441 and the Waveshare HAT (INR 2,160).

Do not use earlier figures. INR 5,010 included the INMP441 and left out the battery and enclosure.
USD 21 and USD 64.54 belong to an older custom board and to a proposal whose rupee and dollar values
did not agree.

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

`enclosure/` holds a case to print in PETG or ASA. It has not been printed or tested for water, heat or bees.

## Picture of the gateway

`docs/figures/beevil_knievel_gateway_hardware.jpg` shows the Raspberry Pi with the Waveshare HAT. It is the
only photograph of our hardware. Photographer: to be confirmed. No node has been on a hive.
