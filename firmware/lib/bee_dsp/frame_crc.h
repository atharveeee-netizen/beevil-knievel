#pragma once
#include <stddef.h>
#include <stdint.h>

namespace bee {
// Opt-in transport only. The canonical v2 structure remains 36 bytes.
inline uint16_t crc16(const uint8_t* p, size_t n) {
    uint16_t crc = 0xffff;
    while (n--) {
        crc ^= uint16_t(*p++) << 8;
        for (int bit = 0; bit < 8; ++bit)
            crc = uint16_t((crc << 1) ^ ((crc & 0x8000) ? 0x1021 : 0));
    }
    return crc;
}
}
