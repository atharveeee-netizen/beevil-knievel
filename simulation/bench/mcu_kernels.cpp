// Entry points for the processor-time simulation. Compiled for the Cortex-M4F of the nRF52840
// from the same headers as the firmware and the host tests.
#include "acoustic.h"
#include "cusum.h"
#include "tinyml_weights.h"
static bee::Acoustic dsp;
static bee::BroodAlarm alarm_(0.5f, 3.0f, 24.f, 20.f, 3.f);
static arm_rfft_fast_instance_f32 fft;
extern "C" {
float input[1024], packed[512], rel[8], result;
uint8_t bytes[8];
__attribute__((noinline)) void f_init() { dsp.init(); arm_rfft_fast_init_512_f32(&fft); }
__attribute__((noinline)) void f_push_1024() { dsp.push(input, 1024); }              // 64 ms of audio: FIR, decimation, one FFT hop
__attribute__((noinline)) void f_fft_512() { arm_rfft_fast_f32(&fft, input, packed, 0); }
__attribute__((noinline)) void f_finish() { result = dsp.finish(rel, bytes); }
__attribute__((noinline)) void f_mlp() { result = beevil_tinyml_predict(input); }
__attribute__((noinline)) void f_alarm() { result = (float)alarm_.update(34.1f, 0.0833f); }
}
int main() { f_init(); f_push_1024(); f_fft_512(); f_finish(); f_mlp(); f_alarm(); for (;;) {} }
