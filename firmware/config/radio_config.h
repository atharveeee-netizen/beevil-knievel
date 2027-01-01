// LoRa settings. Node and receiver must agree on all of them.
#ifndef BEEVIL_RADIO_CONFIG_H
#define BEEVIL_RADIO_CONFIG_H

#define RF_FREQUENCY_MHZ              865.0625f // IN865, channel 0
#define DEFAULT_TX_POWER_DBM          14        // the value used in the link budget
#define LORA_BANDWIDTH_KHZ            125.0f
#define LORA_SPREADING_FACTOR         7
#define LORA_CODING_RATE              5         // 4/5
#define LORA_PREAMBLE_LENGTH          8

#endif
