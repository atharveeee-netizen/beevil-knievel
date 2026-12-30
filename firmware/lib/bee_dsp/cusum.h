#pragma once
#include <stdint.h>
#include <math.h>

namespace bee {
// Active node algorithm: one-sided downward CUSUM against an exponential moving
// average baseline. The caller supplies the hours since the previous accepted
// sample, so the baseline does not depend on the sampling interval. The baseline
// is frozen while the alert is active, so a real cooling event cannot pull the
// reference down towards itself. S_k accumulates once per accepted sample.
struct EmaCusum {
    float S_k = 0;
    float baseline_mean, slack_k, threshold_h, tau_hours;
    bool alert_active = false;
    uint32_t samples_count = 0;
    EmaCusum(float mu, float k, float h, float tau)
        : baseline_mean(mu), slack_k(k), threshold_h(h), tau_hours(tau) {}
    static bool valid(float x) { return isfinite(x) && x >= 20 && x <= 45; }
    bool update(float x, float dt_hours) {
        if (!valid(x)) return false;
        if (samples_count > 0 && !alert_active && dt_hours > 0)
            baseline_mean += (1 - expf(-dt_hours / tau_hours)) * (x - baseline_mean);
        ++samples_count;
        const float d = baseline_mean - x - slack_k;
        S_k = fmaxf(0, S_k + (d > 0 ? d : d * .5f));
        return alert_active = S_k >= threshold_h;
    }
};

// Fixed-baseline variant, kept as the comparison detector in the host replay.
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
