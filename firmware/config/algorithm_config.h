/**
 * ============================================================================
 * BEEVIL KNIEVEL - ON-NODE ALGORITHMS & PROTOCOL CONFIGURATION
 * ============================================================================
 * Algorithms Covered:
 *   1. Brood-nest cooling alarm
 *   2. Circular Blackbox Flash/RAM Logger
 *   3. LIS3DH Tilt Tamper & Knockdown Detection
 *   4. Telemetry Transmission Intervals & Duty Cycle
 *
 * Version: 2.1.0
 * ============================================================================
 */

#ifndef BEEVIL_ALGORITHM_CONFIG_H
#define BEEVIL_ALGORITHM_CONFIG_H

#include <stdint.h>

/**
 * Brood-nest cooling alarm (bee::BroodAlarm in lib/bee_dsp/cusum.h)
 * Checked by replaying real MSPB hive temperatures: see simulation/bench/brood_alarm.py
 * and its result file. The alarm reports a cooling or cold nest. It has not been shown
 * to detect queen loss, and it has not run in a hive.
 */
static const float BROOD_SLACK_C              = 0.50f;   // degrees below baseline that are ignored
static const float BROOD_THRESHOLD_CH         = 3.00f;   // degree-hours of further cooling before the alarm
static const float BROOD_COLD_C               = 20.0f;   // always an alarm below this temperature
static const float BROOD_CLEAR_HOURS          = 3.00f;   // hours back in range before the alarm clears

/**
 * Demonstration build (pio run -e demo): the same rule and limits, but every real minute counts as
 * an hour. A drop from 35 to 28 C alarms in about half a minute instead of about 28 minutes.
 * Every frame then carries STATUS_FLAG_DEMO and the gateway labels the hive as a demo.
 * Never put this build in a hive.
 */
#ifdef BEEVIL_DEMO_ALARM
  #ifdef BEEVIL_FIELD_MODE
    #error "The demo alarm must not be built into a field node"
  #endif
static const float ALARM_TIME_SCALE           = 60.0f;
#else
static const float ALARM_TIME_SCALE           = 1.0f;
#endif

/**
 * Settings of the earlier fixed-baseline detector (bee::BenchCusum). The node no longer
 * uses it. The host replay keeps it as a comparison: it adds a fixed amount per reading,
 * so its behaviour changes with the sampling rate, and it goes quiet below 20 C.
 */
static const float CUSUM_BASELINE_MEAN_C      = 34.82f;
static const float CUSUM_SLACK_K_C            = 0.15f;
static const float CUSUM_THRESHOLD_H          = 1.20f;

/**
 * Non-Volatile Blackbox Circular Buffer Depth
 * Value: 64 records
 * Unit: Records
 * Rationale: 64 records at 5-minute sampling interval provides 5.33 hours of offline telemetry
 *            history during LoRa gateway reboots or transient RF fading.
 */
#define BLACKBOX_BUFFER_CAPACITY              64

/**
 * LIS3DH Tilt Tamper Angle
 * Value: 15.0 degrees
 * Unit: Degrees (°)
 * Rationale: Normal hive settling produces < 2° tilt. An angle exceeding 15° reliably indicates
 *            box knockdown by bears, cattle, high windstorms, or unauthorized physical theft.
 */
static const float TILT_TAMPER_THRESHOLD_DEG  = 15.0f;

/**
 * Telemetry Transmission Timing
 * Units: Milliseconds (ms)
 * Rationale:
 *   - Nominal Field Interval: 300,000 ms (5 minutes). Battery life is NOT established for this build: it has no
 *     sleep mode yet. The paper/ energy budget (2600 mAh cell, 2 %/month self-discharge) models 181 days with
 *     continuous CO2 sensing, 545 days with CO2 duty-cycled to 30 minutes and 728 days without CO2. Replace
 *     with a measured value once paper_q1/human_tasks/02 has been run.
 *   - Benchmark Interval: 5,000 ms (5 seconds) used for automated lab testing and demonstration.
 */
#define NOMINAL_TELEMETRY_INTERVAL_MS         300000UL  // 5 Minutes (Production)
#define BENCHMARK_TELEMETRY_INTERVAL_MS       5000UL    // 5 Seconds (Bench Test)

#endif // BEEVIL_ALGORITHM_CONFIG_H
