// Pure conversions with no Arduino dependency, so the host tests compile the same code.
#pragma once
#include <math.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>
#include "../bee_dsp/frame_crc.h"

namespace bee {
// Sensirion CRC-8: polynomial 0x31, start value 0xFF.
inline uint8_t sensirion_crc(uint8_t a, uint8_t b) {
    uint8_t crc = 0xFF;
    const uint8_t d[2] = {a, b};
    for (uint8_t byte : d) {
        crc ^= byte;
        for (int i = 0; i < 8; ++i) crc = uint8_t(crc & 0x80 ? (crc << 1) ^ 0x31 : crc << 1);
    }
    return crc;
}

// Six SHTC3 bytes (temperature first) to degrees C and % RH. False if a checksum is wrong.
inline bool shtc3_convert(const uint8_t r[6], float& temp_c, float& rh) {
    if (sensirion_crc(r[0], r[1]) != r[2] || sensirion_crc(r[3], r[4]) != r[5]) return false;
    temp_c = -45.f + 175.f * float(uint16_t(r[0]) << 8 | r[1]) / 65536.f;
    rh = 100.f * float(uint16_t(r[3]) << 8 | r[4]) / 65536.f;
    return true;
}

// Frame fields. Anything implausible becomes the "missing" value of the wire format.
inline int16_t temp_field(float c) { return isfinite(c) && c >= -40 && c <= 85 ? int16_t(lroundf(c * 100)) : int16_t(-9999); }
inline uint16_t humidity_field(float rh) { return isfinite(rh) && rh >= 0 && rh <= 100 ? uint16_t(lroundf(rh * 100)) : uint16_t(0xFFFF); }
// A DS18B20 answers exactly 85.0 C after a power loss, before its first conversion.
inline int16_t ds18b20_field(float c) { return c == 85.0f ? int16_t(-9999) : temp_field(c); }

// Temperature the alarm watches when no TMP117 is fitted: the warmest frame probe, which is the one
// nearest the brood. NAN if no probe answered. The alarm compares a nest with its own past, so the
// larger absolute error of a DS18B20 matters less than a steady position.
inline float warmest_probe(const int16_t t[5]) {
    float best = NAN;
    for (int i = 0; i < 5; ++i)
        if (t[i] != -9999 && !(t[i] / 100.f <= best)) best = t[i] / 100.f;
    return best;
}

// Next report: the period plus an independent offset of up to 10 % either way, so two nodes
// that collide once do not collide for ever (simulation/bench/aloha_sim.py).
inline uint32_t jittered_ms(uint32_t period_ms, uint32_t random32) {
    const uint32_t span = period_ms / 5;
    return period_ms - span / 2 + (span ? random32 % (span + 1) : 0);
}

// What the receiver board writes to the gateway's serial port for one radio packet:
// frame, CRC-16 (big-endian), RSSI byte (dBm + 256). This is the format lora_receiver.py reads.
inline size_t bridge_packet(const uint8_t* frame, size_t n, float rssi_dbm, uint8_t* out) {
    if (n != 33 && n != 36 && n != 56) return 0;  // v1, v2, signed v2
    memcpy(out, frame, n);
    const uint16_t crc = crc16(frame, n);
    out[n] = uint8_t(crc >> 8);
    out[n + 1] = uint8_t(crc);
    const long r = lroundf(rssi_dbm);
    out[n + 2] = uint8_t(r < -255 ? 1 : r > -1 ? 255 : r + 256);
    return n + 3;
}
}
