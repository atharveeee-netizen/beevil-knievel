// Cooling alarm and reporting interval.
#ifndef BEEVIL_ALGORITHM_CONFIG_H
#define BEEVIL_ALGORITHM_CONFIG_H

// bee::BroodAlarm in lib/bee_dsp/cusum.h, checked by replaying real MSPB hive temperatures
// (simulation/bench/brood_alarm.py). It reports a cooling or cold nest. It has not been shown to
// detect queen loss, and it has not run in a hive.
static const float BROOD_SLACK_C              = 0.50f;   // degrees below baseline that are ignored
static const float BROOD_THRESHOLD_CH         = 3.00f;   // degree-hours of further cooling before the alarm
static const float BROOD_COLD_C               = 20.0f;   // always an alarm below this temperature
static const float BROOD_CLEAR_HOURS          = 3.00f;   // hours back in range before the alarm clears

// Demonstration build (pio run -e demo): the same rule, but every real minute counts as an hour. A drop
// from 35 to 28 C alarms in about half a minute instead of about 28 minutes. Every frame then carries
// STATUS_FLAG_DEMO and the gateway labels the hive as a demo. Never put this build in a hive.
#ifdef BEEVIL_DEMO_ALARM
  #ifdef BEEVIL_FIELD_MODE
    #error "The demo alarm must not be built into a field node"
  #endif
static const float ALARM_TIME_SCALE           = 60.0f;
#else
static const float ALARM_TIME_SCALE           = 1.0f;
#endif

// Settings of the earlier detector (bee::BenchCusum). Only the host replay uses it, as a comparison.
static const float CUSUM_BASELINE_MEAN_C      = 34.82f;
static const float CUSUM_SLACK_K_C            = 0.15f;
static const float CUSUM_THRESHOLD_H          = 1.20f;

// Battery life at this interval is an estimate that rests on an assumed sleep current
// (simulation/bench/battery_life.py).
#define NOMINAL_TELEMETRY_INTERVAL_MS         300000UL   // field build, 5 minutes
#define BENCHMARK_TELEMETRY_INTERVAL_MS       5000UL     // bench and demo builds, 5 seconds

#endif
