# Protocol HT-02: Hardware Bench Power & Cycle-Count Measurements

> **Status (1 January 2027).** Nothing has been measured. The field build (`pio run -e field`) now sleeps
> between reports, switches the sensor supply and transmits, so sleep current and the energy of one
> report can be measured with it: see step 6 of `docs/BENCH_DAY.md`. Separate numbers for the microphone,
> the transform and the model need a build that marks each phase on a pin. That build does not exist.

**Provenance Tag:** `REAL_BENCH_MEASUREMENT`  
**Target Hardware:** RAKwireless WisBlock RAK4631 (Nordic nRF52840 MCU @ 64 MHz + Semtech SX1262 LoRa transceiver), RAK5005-O baseboard.  
**Measurement Instrument:** Nordic Semiconductor Power Profiler Kit II (PPK2) in Ampere Meter mode (or Keithley 2450 SourceMeter).  
**Authors/Operators:** Atharve Dahima, Srajan Mishra, Dr Vishal Sharma.  

---

## 1. Objectives
1. **Sleep Current ($I_{\text{sleep}}$):** Measure average current in System ON sleep (RTC timer running at 32.768 kHz, RAM retained, SX1262 in sleep mode, sensors unpowered or suspended).
2. **Active Audio & DSP Processing ($I_{\text{active}}, t_{\text{active}}$):** Measure duration and current consumption for:
   - 16 kHz audio capture (2048 samples).
   - 31-tap FIR lowpass filter + 4x decimation to 4 kHz.
   - 512-point real FFT with Hann window and CMSIS-DSP `arm_rfft_fast_f32`.
   - 8 biological band log-energy integration.
   - INT8 TinyML classifier inference (`beevil_tinyml_predict`).
3. **LoRa Transmission Burst ($I_{\text{tx}}, t_{\text{tx}}$):** Measure exact airtime and peak/average current for 36-byte Frame v2 transmission at:
   - +14 dBm (EU868 / IN865 standard).
   - +22 dBm (maximum PA boost).
   - SF7 / BW 125 kHz / CR 4/5 (airtime: 77.06 ms).
   - SF10 / BW 125 kHz / CR 4/5 (airtime: 493.57 ms).
4. **DWT Cycle Counting:** Read ARM Cortex-M4F Data Watchpoint and Trace (DWT) cycle counter (`DWT->CYCCNT`) directly for DSP and TinyML routines.

---

## 2. Hardware Wiring Diagram & Test Setup

```
   [ Nordic PPK2 (Source Meter Mode) ]
          VOUT (3.300 V) ------> J11 VDD / Battery Pin (RAK5005-O)
          GND            ------> GND (RAK5005-O)
          USB to PC      ------> nRF Connect Power Profiler App / CLI
                                 Sampling rate: 100 kHz (10 µs resolution)
```

1. Disconnect any USB cable from RAK4631 micro-USB port (avoids back-powering USB-UART bridge CP2102).
2. Power RAK4631 strictly through PPK2 VOUT pin set to **3.300 V**.
3. Connect PPK2 Digital Logic IN0 to RAK4631 `PIN_LED1` (GPIO toggle for state synchronization).

---

## 3. Step-by-Step Bench Protocol

### Step 3.1: Flash the field build
`pio run -e field -t upload`. It reports at power-up and then about every five minutes, with a random
offset of up to 10 percent. Between reports the processor, the radio and the sensor supply are off.

### Step 3.2: PPK2 Data Logging
1. Launch **nRF Connect for Desktop** -> **Power Profiler**.
2. Select COM port corresponding to PPK2.
3. Configure:
   - Mode: **Source meter**
   - Output voltage: **3300 mV**
   - Enable digital inputs: **D0 (Trigger)**
   - Sample rate: **100,000 samples/sec**
4. Click **Start**. Record at least three reports (about 15 minutes).
5. Stop logging and export CSV to:
   `paper_q1/bench_raw/ppk2_field_build.csv`

### Step 3.3: Processor time
Not possible yet: no build reads the cycle counter. An earlier version of this page showed example
cycle counts here. They were never measured and have been removed. Estimates from an emulator are in
`simulation/bench/README.md`.

---

## 4. Automated Parsing & Ingestion
Run the automated ingestion script once the CSV is placed in `paper_q1/bench_raw/`:
```bash
python -m paper_q1.bench_tools.parse_ppk2 --input paper_q1/bench_raw/ppk2_field_build.csv
```
This script computes mean current, peak current, duration, and energy per phase:
- $E_{\text{sleep}} = V \cdot I_{\text{sleep}} \cdot t_{\text{sleep}}$
- $E_{\text{dsp}} = V \cdot I_{\text{dsp}} \cdot t_{\text{dsp}}$
- $E_{\text{tx}} = V \cdot I_{\text{tx}} \cdot t_{\text{tx}}$
- $E_{\text{cycle}} = E_{\text{sleep}} + E_{\text{dsp}} + E_{\text{tx}}$
Outputs: `paper_q1/results/measured_power_bench.json`.
Macro generation will read these values automatically into `numbers.tex`.
