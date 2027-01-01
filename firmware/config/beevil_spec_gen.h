// Generated from spec/beevil_spec.yaml by: python -m paper_q1.run spec. Do not edit.

#ifndef BEEVIL_SPEC_GEN_H
#define BEEVIL_SPEC_GEN_H

#include <stdint.h>
#include <stdbool.h>

#ifdef __cplusplus
extern "C" {
#endif

// --- SYSTEM ARCHITECTURE ---
#define BEEVIL_PROJECT_NAME            "Beevil Knievel"
#define BEEVIL_NODE_MCU                "Nordic Semiconductor nRF52840 (ARM Cortex-M4F @ 64 MHz, 1MB Flash, 256KB RAM)"

// --- BATTERY & POWER SUBSYSTEM ---
#define BEEVIL_BATTERY_CAPACITY_MAH    3000
#define BEEVIL_BATTERY_CAPACITY_MWH    11100
#define BEEVIL_BATTERY_NOMINAL_VOLT    3.7f
#define BEEVIL_BATTERY_MAX_VOLT        4.2f
#define BEEVIL_BATTERY_CUTOFF_VOLT     3.27f

// --- RADIO CONFIGURATION (SX1262) ---
#define BEEVIL_LORA_FREQ_MHZ           865.0625f
#define BEEVIL_LORA_BANDWIDTH_KHZ      125
#define BEEVIL_LORA_SPREADING_FACTOR   7
#define BEEVIL_LORA_TX_POWER_DBM       14
#define BEEVIL_LORA_PREAMBLE_LEN       8
#define BEEVIL_LORA_AIRTIME_V1_MS      71.94f
#define BEEVIL_LORA_AIRTIME_V2_MS      77.06f

// --- SENSOR PRESENCE BITMASKS ---
#define PRESENCE_FLAG_TMP117           0x0001
#define PRESENCE_FLAG_SCD41            0x0002
#define PRESENCE_FLAG_BME688           0x0004
#define PRESENCE_FLAG_LIS3DH           0x0008
#define PRESENCE_FLAG_VEML7700         0x0010
#define PRESENCE_FLAG_HX711            0x0020
#define PRESENCE_FLAG_DS18B20          0x0040
#define PRESENCE_FLAG_INMP441          0x0080

// --- DISCRETE ALERT BITMASKS ---
#define ALERT_FLAG_BROOD_COOLING       0x80
#define ALERT_FLAG_LOW_BATTERY_SOC     0x20
#define ALERT_FLAG_TILT_TAMPER         0x10
#define STATUS_FLAG_DEMO               0x01

// --- DSP & AUDIO SUBSYSTEM ---
#define BEEVIL_DSP_CAPTURE_FS          16000
#define BEEVIL_DSP_DECIMATION_FACTOR   4
#define BEEVIL_DSP_PROCESSING_FS       4000
#define BEEVIL_DSP_FFT_POINTS          512
#define BEEVIL_DSP_BIN_RES_HZ          7.8125f
#define BEEVIL_DSP_NUM_BANDS           8

// DSP Band Edges (Hz)
#define BEEVIL_DSP_BAND0_MIN_HZ         30
#define BEEVIL_DSP_BAND0_MAX_HZ         100
#define BEEVIL_DSP_BAND1_MIN_HZ         100
#define BEEVIL_DSP_BAND1_MAX_HZ         180
#define BEEVIL_DSP_BAND2_MIN_HZ         180
#define BEEVIL_DSP_BAND2_MAX_HZ         280
#define BEEVIL_DSP_BAND3_MIN_HZ         280
#define BEEVIL_DSP_BAND3_MAX_HZ         380
#define BEEVIL_DSP_BAND4_MIN_HZ         380
#define BEEVIL_DSP_BAND4_MAX_HZ         500
#define BEEVIL_DSP_BAND5_MIN_HZ         500
#define BEEVIL_DSP_BAND5_MAX_HZ         750
#define BEEVIL_DSP_BAND6_MIN_HZ         750
#define BEEVIL_DSP_BAND6_MAX_HZ         1200
#define BEEVIL_DSP_BAND7_MIN_HZ         1200
#define BEEVIL_DSP_BAND7_MAX_HZ         2000

// --- CUSUM ALGORITHM PARAMETERS ---
#define BEEVIL_CUSUM_BASELINE_HOURS    24
#define BEEVIL_CUSUM_SLACK_K_C         0.15f
#define BEEVIL_CUSUM_THRESHOLD_H_C     1.2f

// ----------------------------------------------------------------------------
// WIRE PROTOCOL PAYLOAD DEFINITIONS
// ----------------------------------------------------------------------------
#pragma pack(push, 1)

// Legacy 33-Byte Payload (v1)
typedef struct {
    uint16_t hive_id;                  // 2 bytes: Unique Hive ID
    int16_t  brood_core_temp_c_x100;   // 2 bytes: TMP117 Temp (-9999 if sentinel)
    int16_t  frame_temps_c_x100[5];    // 10 bytes: 5x DS18B20 Probes
    uint16_t humidity_pct_x100;        // 2 bytes: 0-100% scaled x100
    uint16_t voc_gas_kohm_x10;         // 2 bytes: kOhms scaled x10
    uint16_t co2_ppm;                  // 2 bytes: SCD41 CO2 (400-10000)
    uint16_t weight_kg_x100;           // 2 bytes: HX711 gross kg scaled x100
    uint16_t lux;                      // 2 bytes: VEML7700 Lux
    uint8_t  tilt_deg;                 // 1 byte: Tilt angle (OR'd with flags in v1)
    uint8_t  fft_energy_bands[8];      // 8 bytes: Normalized acoustic sub-bands
} BeevilPayloadV1;                     // sizeof == 33 bytes

// 36-byte frame, version 2
typedef struct {
    uint16_t hive_id;                  // 2 bytes: Unique Hive ID (0x0001 - 0xFFFF)
    uint16_t seq;                      // 2 bytes: Rolling Sequence Counter (0 - 65535)
    int16_t  brood_core_temp_c_x100;   // 2 bytes: TMP117 Temp (-9999 if sentinel)
    int16_t  frame_temps_c_x100[5];    // 10 bytes: 5x DS18B20 Probes (-9999 if sentinel)
    uint16_t humidity_pct_x100;        // 2 bytes: Relative Humidity scaled x100
    uint16_t voc_gas_kohm_x10;         // 2 bytes: VOC Gas Resistance scaled x10
    uint16_t co2_ppm;                  // 2 bytes: Sensirion SCD41 CO2 ppm
    uint16_t weight_kg_x100;           // 2 bytes: Hive scale gross kg scaled x100
    uint16_t lux;                      // 2 bytes: Ambient Lux
    uint8_t  tilt_deg;                 // 1 byte: STRICT physical tilt angle (0 to 90 deg)
    uint8_t  flags;                    // 1 byte: Discrete alert and status bitmask
    uint8_t  fft_energy_bands[8];      // 8 bytes: Normalized acoustic sub-bands
} BeevilPayloadV2;                     // sizeof == 36 bytes

#pragma pack(pop)

#define BEEVIL_PAYLOAD_V1_SIZE         sizeof(BeevilPayloadV1)
#define BEEVIL_PAYLOAD_V2_SIZE         sizeof(BeevilPayloadV2)

#ifdef __cplusplus
}
#endif

#endif // BEEVIL_SPEC_GEN_H
