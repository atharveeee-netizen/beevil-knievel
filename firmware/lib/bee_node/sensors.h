// Drivers for the sensors on the parts list: SHTC3, up to five DS18B20, and an optional PDM
// microphone. Compiled only, not tried on a board.
#pragma once
#include <Arduino.h>
#include <DallasTemperature.h>
#include <OneWire.h>
#include <Wire.h>
#include "convert.h"
#include "hardware_config.h"

namespace bee {
class Shtc3 {
    static constexpr uint8_t ADDR = 0x70;
    static bool command(uint16_t c) {
        Wire.beginTransmission(ADDR);
        Wire.write(uint8_t(c >> 8));
        Wire.write(uint8_t(c));
        return Wire.endTransmission() == 0;
    }
public:
    static bool read(float& temp_c, float& rh) {
        if (!command(0x3517)) return false;       // wake up
        delay(1);
        uint8_t r[6];
        bool ok = command(0x7866);                // normal mode, temperature first
        if (ok) {
            delay(15);
            ok = Wire.requestFrom(ADDR, uint8_t(6)) == 6;
            for (uint8_t& b : r) b = uint8_t(Wire.read());
        }
        command(0xB098);                          // back to sleep
        return ok && shtc3_convert(r, temp_c, rh);
    }
};

class FrameProbes {
    OneWire wire{PIN_ONEWIRE_BROOD_GRID};
    DallasTemperature bus{&wire};
public:
    uint8_t count = 0;
    void begin() {
        bus.begin();
        bus.setResolution(12);
        bus.setWaitForConversion(false);
        count = bus.getDeviceCount() > 5 ? 5 : bus.getDeviceCount();
    }
    // Probes are reported in the order of their factory addresses.
    void read(int16_t out[5]) {
        for (int i = 0; i < 5; ++i) out[i] = -9999;
        if (!count) return;
        bus.requestTemperatures();
        delay(750);
        for (uint8_t i = 0; i < count; ++i) out[i] = ds18b20_field(bus.getTempCByIndex(i));
    }
};
}

#ifdef BEEVIL_PDM_MIC
// The nRF52840 can only clock 24-bit I2S slots (48 clocks per frame). INMP441-type microphones
// expect 64, so this driver uses the chip's PDM input and a PDM microphone instead.
#include <PDM.h>
#include "../bee_dsp/acoustic.h"
namespace bee {
class Microphone {
    static volatile int available_samples;
    static int16_t block[256];
    static void ready() { available_samples = PDM.read(block, sizeof block) / 2; }
    Acoustic dsp;
public:
    static constexpr float SECONDS = 1.0f;
    float level_db = NAN;  // sound power of the last capture over all bands, in dB with an arbitrary zero
    // One second of sound to the eight band bytes of the frame. False if the microphone is silent.
    bool capture(uint8_t bytes[8]) {
        dsp = Acoustic();
        if (!dsp.init()) return false;
        PDM.setBufferSize(sizeof block);
        PDM.onReceive(ready);
        if (!PDM.begin(1, BEEVIL_DSP_CAPTURE_FS)) return false;
        uint32_t need = uint32_t(SECONDS * BEEVIL_DSP_CAPTURE_FS);
        const uint32_t start = millis();
        while (need && millis() - start < 3000) {
            if (!available_samples) { delay(1); continue; }
            float x[256];
            const unsigned n = unsigned(available_samples);
            for (unsigned i = 0; i < n; ++i) x[i] = block[i] / 32768.f;
            available_samples = 0;
            dsp.push(x, n);
            need -= need < n ? need : n;
        }
        PDM.end();
        float rel[8];
        const float power = dsp.finish(rel, bytes);
        const bool ok = power > 1e-9f && !need;
        level_db = ok ? 10 * log10f(power) : NAN;
        return ok;
    }
};
volatile int Microphone::available_samples = 0;
int16_t Microphone::block[256];
}
#endif
