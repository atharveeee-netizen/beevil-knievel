# Bench day

A plan for the first day with real boards. Nothing in this project has been measured yet, so every
result from this day is new, including failures. Allow about six hours for two people.

`tools/bench_log.py` records each test in its own folder under `paper_q1/bench_raw/`, checks it and
prints PASS or FAIL. It has no simulation mode. Commit every folder, also the failed ones.

## Bring

| For | Items |
|---|---|
| Everything | Laptop with this repository, two RAK4631 on base boards, two USB **data** cables, labels and a pen |
| Sensors | DS18B20 probe and a 4.7 kOhm resistor, SHTC3, TMP117 if you have one |
| Radio | Two 865 MHz antennas, a tape measure |
| Temperature | Crushed ice, a flask, warm water, an accurate thermometer, a stirrer |
| Current | Nordic Power Profiler Kit II (borrow one) |
| Sound, optional | Five to ten **PDM** microphone modules, a speaker, a box to fix positions |

**Never switch a radio on without its antenna.** It can damage the radio.

## The day before

```bash
python -m pip install -r requirements-lock.txt platformio
bash scripts/fetch_cmsis_dsp.sh
pio run -e bench -e demo -e field -e receiver
python -m gateway.demo                      # the dashboard with simulated hives: http://127.0.0.1:8000
```

Label the boards A (node) and B (receiver). Find their ports with `pio device list`. The examples
use COM5 for A and COM6 for B.

## 1. First power-up (30 minutes)

Wire the sensors with the power off ([pins](../hardware/README.md)). Then:

```bash
pio run -e bench -t upload --upload-port COM5
python -m tools.bench_log bringup --port COM5 --board A --by "Your name"
```

Photograph the wired board with its label, and put the picture in the folder of this run.

| If it fails | Try |
|---|---|
| Port does not open | Another cable (many carry power only), or press reset twice quickly for the boot loader |
| No temperature | Is the 4.7 kOhm resistor between data and 3.3 V? Is data on P0.04? |
| No humidity | Swap data and clock. They are P0.13 and P0.14 |
| Radio does not send | Send `SCAN` in the serial monitor and note the code after `SX1262_TRANSCEIVER` |

## 2. The dashboard (15 minutes)

One board is enough. Two terminals:

```bash
BEEVIL_API_KEY=bench BEEVIL_VIEW_PASSWORD=choose-one python -m gateway.server
BEEVIL_API_KEY=bench python -m gateway.usb_node --port COM5
```

In PowerShell, set the values first: `$env:BEEVIL_API_KEY="bench"`. Open `http://127.0.0.1:8000`,
log in, and hold the probe in your hand. The temperature should rise within a few seconds. Only one
program can use a port, so stop this before the next test.

## 3. The cooling alarm (30 minutes)

```bash
pio run -e demo -t upload --upload-port COM5
python -m tools.bench_log alarm --port COM5 --board A --by "Your name"
```

The demo build uses the same rule with a clock that runs 60 times faster. In simulation a drop from
35 to 28 C raises the alarm after about 30 seconds, and about 28 minutes in the normal build. A real
probe also needs time to cool, so expect a little longer. Every frame is marked, and the dashboard
says "Demonstration node". If you have time, repeat it with the normal build.

**Showing it to judges:** keep the probe in warm water (34 to 36 C) from the start, because the alarm
compares the nest with its own past. Then move it to cool water. To clear the alarm, put it back for
three minutes. Say that the clock runs faster.

## 4. One radio link (1 hour)

The most important test. Nothing shows yet that one board can hear the other.

```bash
pio run -e bench -t upload --upload-port COM5
pio run -e receiver -t upload --upload-port COM6
python -m tools.bench_log radio --port COM5 --receiver COM6 --board A --by "Your name" --distance 2
```

Start two metres apart. If packets arrive, repeat at 10, 50, 100 and 200 metres with a second laptop
or a long cable. Each run adds a line to `paper_q1/bench_raw/radio.csv`.

**Signed frames.** Make a master key with `openssl rand -hex 32`, keep it outside the repository, and
set it as `BEEVIL_RADIO_KEY`. Then `python -m gateway.node_key 1` prints a line to send to the node
in the serial monitor. Run the radio test again, and check that the frames still arrive after a reset.

## 5. Temperature calibration (1 hour)

```bash
python -m tools.bench_log temperature --port COM5 --board A --by "Your name"
```

The program asks for the thermometer reading in ice water and in warm water, and prints the error of
each sensor. Write down the thermometer's model and accuracy in `--notes`.

## 6. Sleep current (1 hour)

The number everyone asks for. Flash the field build: `pio run -e field -t upload`. Then unplug USB,
power the board from the profiler (3.7 V to the battery connector), and record ten minutes in
Nordic's app: one report, then sleep. Export the CSV into `paper_q1/bench_raw/` and run:

```bash
python -m paper_q1.bench_tools.parse_ppk2 --input paper_q1/bench_raw/your_file.csv
```

Details are in [protocol 02](../paper_q1/human_tasks/02_hardware_bench_measurements.md). Do not expect
the microamps in the data sheets: this build has never been tuned.

## 7. Microphones, optional (1 hour)

This would strengthen the sensors paper most, because it adds data of your own. It shows how much
loudness differs between microphones of one type. It needs PDM microphones. The INMP441 on the
parts list will probably not work with this chip.

```bash
pio run -e bench_sound -t upload --upload-port COM5
python -m tools.bench_log tone --port COM5 --board A --by "Your name" --mic 1 --tone 500
python -m tools.bench_log compare
```

Fix the speaker and mark the microphone's position. Do not touch the volume. Number each microphone,
test each one three times, and change the order between rounds.

## Before you leave

1. Fill in [the inventory](../paper_q1/human_tasks/hardware_inventory.md): only parts that worked.
2. Copy the folder `paper_q1/bench_raw/` to a second place, then commit it.
3. Update [the bring-up status](HARDWARE_BRINGUP_STATUS.md) with the date, the board and what failed.
