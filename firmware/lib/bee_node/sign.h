// Signed radio frame: the 36-byte frame, a 64-bit counter (little-endian), and the first 12 bytes
// of HMAC-SHA256 over both. gateway/frame_auth.py is the other end, and the host tests compare them.
// It proves which node sent a frame and that it is new. It does not hide the contents.
#pragma once
#include <stddef.h>
#include <stdint.h>
#include <string.h>

namespace bee {
class Sha256 {
    uint32_t h[8];
    uint8_t block[64];
    uint64_t length = 0;
    static uint32_t rotr(uint32_t x, int n) { return x >> n | x << (32 - n); }
    void compress() {
        static const uint32_t K[64] = {
            0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
            0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
            0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
            0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
            0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
            0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
            0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
            0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2};
        uint32_t w[64], v[8];
        for (int i = 0; i < 16; ++i)
            w[i] = uint32_t(block[4*i]) << 24 | uint32_t(block[4*i+1]) << 16 | uint32_t(block[4*i+2]) << 8 | block[4*i+3];
        for (int i = 16; i < 64; ++i)
            w[i] = w[i-16] + (rotr(w[i-15],7) ^ rotr(w[i-15],18) ^ w[i-15] >> 3) + w[i-7] + (rotr(w[i-2],17) ^ rotr(w[i-2],19) ^ w[i-2] >> 10);
        memcpy(v, h, sizeof v);
        for (int i = 0; i < 64; ++i) {
            const uint32_t a = v[0], e = v[4];
            const uint32_t t1 = v[7] + (rotr(e,6) ^ rotr(e,11) ^ rotr(e,25)) + ((e & v[5]) ^ (~e & v[6])) + K[i] + w[i];
            const uint32_t t2 = (rotr(a,2) ^ rotr(a,13) ^ rotr(a,22)) + ((a & v[1]) ^ (a & v[2]) ^ (v[1] & v[2]));
            memmove(v + 1, v, 7 * sizeof v[0]);
            v[4] += t1;
            v[0] = t1 + t2;
        }
        for (int i = 0; i < 8; ++i) h[i] += v[i];
    }
public:
    Sha256() {
        static const uint32_t H[8] = {0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19};
        memcpy(h, H, sizeof h);
    }
    void add(const uint8_t* p, size_t n) {
        while (n--) {
            block[length++ % 64] = *p++;
            if (length % 64 == 0) compress();
        }
    }
    void finish(uint8_t out[32]) {
        const uint64_t bits = length * 8;
        const uint8_t one = 0x80, zero = 0;
        add(&one, 1);
        while (length % 64 != 56) add(&zero, 1);
        for (int i = 7; i >= 0; --i) { const uint8_t b = uint8_t(bits >> 8 * i); add(&b, 1); }
        for (int i = 0; i < 32; ++i) out[i] = uint8_t(h[i / 4] >> (24 - 8 * (i % 4)));
    }
};

constexpr size_t SIGNED_SIZE = 36 + 8 + 12;

inline void sign_frame(const uint8_t frame[36], uint64_t counter, const uint8_t key[32], uint8_t out[SIGNED_SIZE]) {
    static const char label[] = "beevil-v2-auth-1";  // sent to the hash with its closing zero byte
    memcpy(out, frame, 36);
    for (int i = 0; i < 8; ++i) out[36 + i] = uint8_t(counter >> 8 * i);
    uint8_t pad[64], digest[32];
    for (int i = 0; i < 64; ++i) pad[i] = uint8_t(i < 32 ? key[i] ^ 0x36 : 0x36);
    Sha256 inner;
    inner.add(pad, 64);
    inner.add(reinterpret_cast<const uint8_t*>(label), sizeof label);
    inner.add(out, 44);
    inner.finish(digest);
    for (uint8_t& b : pad) b ^= 0x36 ^ 0x5c;
    Sha256 outer;
    outer.add(pad, 64);
    outer.add(digest, 32);
    outer.finish(digest);
    memcpy(out + 44, digest, 12);
}

// 64 hexadecimal digits to 32 bytes. False if anything else is given.
inline bool parse_key(const char* hex, uint8_t key[32]) {
    if (strlen(hex) != 64) return false;
    for (int i = 0; i < 64; ++i) {
        const char c = hex[i];
        const int v = c >= '0' && c <= '9' ? c - '0' : c >= 'a' && c <= 'f' ? c - 'a' + 10 : c >= 'A' && c <= 'F' ? c - 'A' + 10 : -1;
        if (v < 0) return false;
        key[i / 2] = uint8_t(i % 2 ? key[i / 2] | v : v << 4);
    }
    return true;
}
}
