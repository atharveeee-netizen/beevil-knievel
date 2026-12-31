// SX1262 inside the RAK4631, shared by the node and the receiver so both ends use one setting.
// Compiles and is simulated only. It has not been tried on a board.
#pragma once
#include <RadioLib.h>
#include <SPI.h>
#include "radio_config.h"
#include "beevil_spec_gen.h"

namespace bee {
// Fixed connections inside the module (RAKwireless RAK4631 documentation)
enum : uint8_t { LORA_POWER = 37, LORA_RESET = 38, LORA_NSS = 42, LORA_SCK = 43, LORA_MOSI = 44, LORA_MISO = 45, LORA_BUSY = 46, LORA_DIO1 = 47 };

class Radio {
    SPIClass spi{NRF_SPIM2, LORA_MISO, LORA_SCK, LORA_MOSI};
    SX1262 chip{new Module(LORA_NSS, LORA_DIO1, LORA_RESET, LORA_BUSY, spi)};
public:
    int error = RADIOLIB_ERR_UNKNOWN;

    bool begin() {
        pinMode(LORA_POWER, OUTPUT);
        digitalWrite(LORA_POWER, HIGH);  // supply of the antenna switch
        delay(10);
        spi.begin();
        // private sync word, 1.8 V TCXO on DIO3, antenna switch on DIO2
        error = chip.begin(RF_FREQUENCY_MHZ, LORA_BANDWIDTH_KHZ, LORA_SPREADING_FACTOR, LORA_CODING_RATE, RADIOLIB_SX126X_SYNC_WORD_PRIVATE,
                           DEFAULT_TX_POWER_DBM, LORA_PREAMBLE_LENGTH, 1.8f, false);
        if (error == RADIOLIB_ERR_NONE) error = chip.setDio2AsRfSwitch(true);
        if (error == RADIOLIB_ERR_NONE) error = chip.setCRC(2);
        return error == RADIOLIB_ERR_NONE;
    }
    bool send(const uint8_t* p, size_t n) { return (error = chip.transmit(const_cast<uint8_t*>(p), n)) == RADIOLIB_ERR_NONE; }
    void sleep() { chip.sleep(); digitalWrite(LORA_POWER, LOW); }
    void wake() { digitalWrite(LORA_POWER, HIGH); chip.standby(); }
    // Blocks for one packet or a timeout. Returns its length, 0 for nothing, -1 for a damaged packet.
    int receive(uint8_t* p, size_t max, float& rssi) {
        error = chip.receive(p, max);
        if (error == RADIOLIB_ERR_RX_TIMEOUT) return 0;
        if (error != RADIOLIB_ERR_NONE) return -1;
        rssi = chip.getRSSI();
        return int(chip.getPacketLength());
    }
};
}
