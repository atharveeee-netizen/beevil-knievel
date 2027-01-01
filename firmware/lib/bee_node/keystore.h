// The node's signing key and boot count, kept in the chip's own flash.
//
// The counter in a signed frame is boot count x 2^32 + frames since boot. Flash is therefore written
// once per boot instead of once per frame, and a counter is never used twice, even after a power cut:
// nothing is signed until the new boot count has been stored.
// The key can be read by anyone who holds the board. Compiled only, not tried on a board.
#pragma once
#include <Adafruit_LittleFS.h>
#include <InternalFileSystem.h>
#include "sign.h"

namespace bee {
class KeyStore {
    struct Record { uint8_t key[32]; uint32_t boots; } rec{};
    uint32_t sent = 0;

    bool save() {
        using namespace Adafruit_LittleFS_Namespace;
        InternalFS.remove("/key.new");
        File f = InternalFS.open("/key.new", FILE_O_WRITE);
        if (!f) return false;
        const bool ok = f.write(reinterpret_cast<const uint8_t*>(&rec), sizeof rec) == sizeof rec;
        f.close();
        return ok && InternalFS.rename("/key.new", "/key");  // replaces the old file in one step
    }
public:
    bool present = false;  // a key has been given to this node
    bool ready = false;    // and frames can be signed

    void begin() {
        using namespace Adafruit_LittleFS_Namespace;
        InternalFS.begin();
        File f = InternalFS.open("/key", FILE_O_READ);
        present = f && f.read(&rec, sizeof rec) == int(sizeof rec);
        if (f) f.close();
        if (present) { ++rec.boots; ready = save(); }
    }
    bool set(const char* hex) {
        uint8_t key[32];
        if (!parse_key(hex, key)) return false;
        memcpy(rec.key, key, sizeof key);
        ++rec.boots;
        sent = 0;
        present = true;
        return ready = save();
    }
    void sign(const uint8_t frame[36], uint8_t out[SIGNED_SIZE]) { sign_frame(frame, uint64_t(rec.boots) << 32 | ++sent, rec.key, out); }
};
}
