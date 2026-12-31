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
