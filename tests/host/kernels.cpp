#include "cusum.h"
#include "algorithm_config.h"
#ifndef BEE_NO_FFT
#include "acoustic.h"
extern "C" float extract(const float* x, unsigned n, unsigned block, float* rel, uint8_t* bytes) {
    bee::Acoustic dsp;
    if (!dsp.init() || !block) return -1;
    while (n) {
        const unsigned k = n < block ? n : block;
        dsp.push(x,k);
        n -= k;
        x += k;
    }
    return dsp.finish(rel, bytes);
}
#endif
extern "C" void replay(const float* x, unsigned n, int rolling, float h, float* scores, uint8_t* alerts) {
    bee::BenchCusum bench(CUSUM_BASELINE_MEAN_C, CUSUM_SLACK_K_C, CUSUM_THRESHOLD_H);
    bee::PageCusum<24> page(.25f, h);
    for (unsigned i=0; i<n; ++i) {
        alerts[i] = rolling ? page.update(x[i]) : bench.update(x[i]);
        scores[i] = rolling ? page.S_k : bench.S_k;
    }
}
// dt_h[i] is the time in hours since reading i-1. p = {k, h, tau, cold, clear}
extern "C" void brood_alarm(const float* x, const float* dt_h, unsigned n, const float* p, float* score, uint8_t* state) {
    bee::BroodAlarm a(p[0], p[1], p[2], p[3], p[4]);
    for (unsigned i=0; i<n; ++i) {
        state[i] = a.update(x[i], dt_h[i]);
        score[i] = a.score;
    }
}
extern "C" void node_alarm_settings(float* p) {
    p[0] = BROOD_SLACK_C; p[1] = BROOD_THRESHOLD_CH; p[2] = 24; p[3] = BROOD_COLD_C; p[4] = BROOD_CLEAR_HOURS;
}
#include "../../firmware/lib/bee_node/convert.h"
extern "C" int shtc3(const uint8_t* r, float* out) { return bee::shtc3_convert(r, out[0], out[1]); }
extern "C" int fields(float t, float rh, float probe, int* out) {
    out[0] = bee::temp_field(t); out[1] = bee::humidity_field(rh); out[2] = bee::ds18b20_field(probe); return 0;
}
extern "C" unsigned jitter(unsigned period, unsigned r) { return bee::jittered_ms(period, r); }
extern "C" unsigned bridge(const uint8_t* f, unsigned n, float rssi, uint8_t* out) { return unsigned(bee::bridge_packet(f, n, rssi, out)); }
#include "../../firmware/lib/bee_node/sign.h"
extern "C" void sign(const uint8_t* f, uint64_t counter, const uint8_t* key, uint8_t* out) { bee::sign_frame(f, counter, key, out); }
extern "C" void sha256(const uint8_t* p, unsigned n, uint8_t* out) { bee::Sha256 s; s.add(p, n); s.finish(out); }
extern "C" int parse_key(const char* hex, uint8_t* out) { return bee::parse_key(hex, out); }
extern "C" float warmest(const int16_t* t) { return bee::warmest_probe(t); }
