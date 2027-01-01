// Pins of the RAK4631 on a RAK5005-O base board. Arduino pin N is GPIO N.
#ifndef BEEVIL_HARDWARE_CONFIG_H
#define BEEVIL_HARDWARE_CONFIG_H

#ifndef LED_GREEN
  #define LED_GREEN                   35       // P1.03
#endif
#ifndef LED_BLUE
  #define LED_BLUE                    36       // P1.04
#endif

#ifndef WB_IO2
  #define WB_IO2                      34       // P1.02, sensor supply: HIGH is on
#endif

#define PIN_ONEWIRE_BROOD_GRID        4        // P0.04, DS18B20 data with 4.7 kOhm to 3.3 V

// Battery voltage: pin A0 (P0.05) behind the fixed 1.5M and 1.0M divider of the base board.
#define PIN_VBAT_SENSE                A0
static const float ADC_FULL_SCALE_MV  = 3600.0f;
static const float ADC_COUNTS         = 4096.0f;
static const float VBAT_DIVIDER_RATIO = 1.7333f;

// Hive number sent in every frame. Give each node its own, e.g. build_flags = -D BEEVIL_HIVE_ID=12
#ifndef BEEVIL_HIVE_ID
  #define BEEVIL_HIVE_ID              1
#endif
#if BEEVIL_HIVE_ID < 1 || BEEVIL_HIVE_ID > 65535
  #error "BEEVIL_HIVE_ID must be between 1 and 65535"
#endif

#endif
