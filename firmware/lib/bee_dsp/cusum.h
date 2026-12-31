#pragma once
#include <stdint.h>
#include <math.h>

namespace bee {
// Active node alarm for a cooling brood nest.
//
// The score is in degree-hours, so sampling every 10 s or every 15 min gives the
// same answer. The baseline is a moving average that stops while an alarm is on,
// so a cooling nest cannot drag its own reference down. The cooling alarm clears
// after the nest has been back within the slack for clear_hours. A nest below
// cold_c is always an alarm: a dead colony must never read as "no alert".
struct BroodAlarm {
    enum State : uint8_t { OK = 0, COOLING = 1, COLD = 2 };
    float slack_k, threshold_h, tau_hours, cold_c, clear_hours;
    float baseline_mean = 0, score = 0, recovered_hours = 0;
    bool primed = false;
    State state = OK;

    BroodAlarm(float k, float h, float tau, float cold, float clear)
        : slack_k(k), threshold_h(h), tau_hours(tau), cold_c(cold), clear_hours(clear) {}

    static bool plausible(float x) { return isfinite(x) && x > -40 && x < 60; }

    // dt_hours: time since the previous accepted reading (0 for the first one).
    State update(float x, float dt_hours) {
        if (!plausible(x)) return state;           // sensor fault: keep the last state
        if (!(dt_hours >= 0)) dt_hours = 0;
        if (dt_hours > 1) dt_hours = 1;            // do not integrate across a gap
        if (!primed) {                             // start inside the regulated brood range
            baseline_mean = fminf(fmaxf(x, 32.f), 36.f);
            primed = true;
        }
        const float deficit = baseline_mean - x - slack_k;
        if (state == OK) baseline_mean += (1 - expf(-dt_hours / tau_hours)) * (x - baseline_mean);
        score = fmaxf(0, score + deficit * dt_hours);
        recovered_hours = deficit <= 0 ? recovered_hours + dt_hours : 0;
        if (x < cold_c) {
            state = COLD;
        } else if (score >= threshold_h && deficit > 0) {
            state = COOLING;
        } else if (state != OK && recovered_hours >= clear_hours) {
            state = OK;
            score = 0;
        } else if (state == COLD) {
            state = COOLING;
        }
        return state;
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
