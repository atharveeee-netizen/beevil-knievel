#pragma once
#include <stdint.h>
#include <math.h>

namespace bee {
// Active bench algorithm. Seconds per update are supplied by the caller.
struct BenchCusum {
    float S_k = 0;
    float baseline_mean, slack_k, threshold_h;
    bool alert_active = false;
    uint32_t samples_count = 0;
    BenchCusum(float mu, float k, float h) : baseline_mean(mu), slack_k(k), threshold_h(h) {}
    bool update(float x) {
        if (!isfinite(x) || x < 20 || x > 45) return false;
        ++samples_count;
        const float d = baseline_mean - x - slack_k;
        S_k = fmaxf(0, S_k + (d > 0 ? d : d * .5f));
        return alert_active = S_k >= threshold_h;
    }
};

// Candidate for uniformly spaced samples. Includes current sample, no look-ahead.
// Reset on gaps. Window=24 means 24 hours ONLY for hourly input.
template<unsigned Window>
struct PageCusum {
    static_assert(Window >= 4, "four samples required for startup");
    float buffer[Window] = {};
    unsigned count = 0, pos = 0;
    float S_k = 0, slack, threshold;
    PageCusum(float k, float h) : slack(k), threshold(h) {}
    bool update(float x) {
        if (!isfinite(x) || x < 20 || x > 45) {
            count = pos = 0;
            S_k = 0;
            return false;
        }
        buffer[pos] = x;
        pos = (pos + 1) % Window;
        if (count < Window) ++count;
        if (count < 4) return false;
        float sorted[Window];
        for (unsigned i = 0; i < count; ++i) {
            unsigned j = i;
            while (j > 0 && sorted[j-1] > buffer[i]) {
                sorted[j] = sorted[j-1];
                --j;
            }
            sorted[j] = buffer[i];
        }
        const float median = (sorted[(count-1)/2] + sorted[count/2]) * .5f;
        S_k = fmaxf(0, S_k + (median - x - slack));
        if (S_k <= threshold) return false;
        S_k = 0;
        return true;
    }
};
}
