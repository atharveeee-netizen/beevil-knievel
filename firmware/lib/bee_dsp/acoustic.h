#pragma once
#include <math.h>
#include <stdint.h>
#include <string.h>
#include "dsp/transform_functions.h"
#include "beevil_spec_gen.h"
#include "fir_taps.h"

namespace bee {
// One instance per clip. Static storage recommended on small embedded stacks.
// Feed normalized mono 16 kHz samples. Call finish once after the last block.
class Acoustic {
    static_assert(BEEVIL_DSP_FFT_POINTS == 512 && BEEVIL_DSP_DECIMATION_FACTOR == 4 &&
                  BEEVIL_DSP_CAPTURE_FS == 16000, "regenerate DSP constants");
    arm_rfft_fast_instance_f32 fft;
    float history[31] = {}, frame[512] = {}, scratch[512], packed[512], sums[8] = {};
    unsigned head = 0, phase = 0, fill = 0, frames = 0;

    void accumulate() {
        for (unsigned i=0; i<512; ++i) scratch[i] = frame[i]*hann[i];
        arm_rfft_fast_f32(&fft, scratch, packed, 0);
        // Match the reference's floor/ceil edge convention, including shared bins.
        // DC and Nyquist share packed[0:2]. Neither is in a target band.
        static const int edge[] = {
            BEEVIL_DSP_BAND0_MIN_HZ, BEEVIL_DSP_BAND1_MIN_HZ,
            BEEVIL_DSP_BAND2_MIN_HZ, BEEVIL_DSP_BAND3_MIN_HZ,
            BEEVIL_DSP_BAND4_MIN_HZ, BEEVIL_DSP_BAND5_MIN_HZ,
            BEEVIL_DSP_BAND6_MIN_HZ, BEEVIL_DSP_BAND7_MIN_HZ, BEEVIL_DSP_BAND7_MAX_HZ
        };
        for (unsigned b=0; b<8; ++b) {
            int first = int(floorf(edge[b]/BEEVIL_DSP_BIN_RES_HZ));
            int end = int(ceilf(edge[b+1]/BEEVIL_DSP_BIN_RES_HZ));
            float energy = 0;
            for (int k=first; k<end; ++k)
                energy += packed[2*k]*packed[2*k] + packed[2*k+1]*packed[2*k+1];
            sums[b] += energy/512.f;
        }
        ++frames;
        memmove(frame, frame+256, 256*sizeof(float));
        fill = 256;
    }
public:
    // The size-specific call links only the 512-point tables. The generic one links every size.
    bool init() { return arm_rfft_fast_init_512_f32(&fft) == ARM_MATH_SUCCESS; }
    void push(const float* x, unsigned n) {
        for (unsigned i=0; i<n; ++i) {
            history[head] = x[i];
            if (phase == 0) {
                float y = 0;
                for (unsigned k=0; k<31; ++k) y += fir[k]*history[(head+31-k)%31];
                frame[fill++] = y;
                if (fill == 512) accumulate();
            }
            head = (head+1)%31;
            phase = (phase+1)%4;
        }
    }
    float finish(float rel[8], uint8_t bytes[8]) {
        if (!frames) accumulate();  // initially zero-padded
        float total = 0;
        for (float v : sums) total += v/frames;
        for (unsigned i=0; i<8; ++i) {
            rel[i] = sums[i]/frames/(total+1.e-10f);
            bytes[i] = uint8_t(nearbyintf(255*rel[i]));
        }
        return total;
    }
};
}
