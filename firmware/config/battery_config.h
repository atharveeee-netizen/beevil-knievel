// Battery charge from its voltage, for one lithium-ion cell. Typical values, not measured on our cell.
#ifndef BEEVIL_BATTERY_CONFIG_H
#define BEEVIL_BATTERY_CONFIG_H

static const float VBAT_MAX_FULL_MV           = 4200.0f;
static const float OCV_PT_90_MV               = 4050.0f;
static const float OCV_PT_70_MV               = 3920.0f;
static const float OCV_PT_40_MV               = 3810.0f;
static const float OCV_PT_20_MV               = 3730.0f;
static const float OCV_PT_10_MV               = 3650.0f;
static const float VBAT_MIN_EMPTY_MV          = 3270.0f;

// A cold cell reads low. Assumed correction, not measured.
static const float VBAT_TEMP_COEFF_MV_PER_C   = 0.80f;
static const float VBAT_TEMP_BASELINE_C       = 25.0f;

static const float LOW_BATTERY_ALERT_SOC_PCT  = 15.0f;

#endif
