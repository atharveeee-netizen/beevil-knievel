"""
SIMULATION. Packet loss of the 36-byte LoRa frame against received power and distance.

Each symbol is a chirp in white Gaussian noise, detected by de-chirping and taking the largest
FFT bin. The receiver has perfect timing and frequency, so real hardware will be a little worse.
Coding rate 4/5 can detect errors but not correct them, so one wrong payload symbol loses the
packet. The eight header symbols use coding rate 4/8 and a coarser grid (SF - 2).

The distance curves add the path-loss model of the conference paper (two-ray ground reflection
plus 50 m of orchard canopy) and 6 dB log-normal shadowing. No radio was involved.

Run:  python -m simulation.bench.lora_reception
"""
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

HERE = Path(__file__).parent
BW, NOISE_FIGURE = 125e3, 6.0
FLOOR = -174 + 10 * np.log10(BW) + NOISE_FIGURE
FRAME = 36
# link budget of paper/main.tex: transmit power, antennas, cable and hive-body losses
FIXED_DB = 14 + 2.15 - 0.5 - 8.7 + 3 - 1
H_NODE, H_GATEWAY, FREQ = 0.5, 4.0, 865.0625e6
PACKETS = 20000


def payload_symbols(sf, n=FRAME):
    return 8 + int(np.ceil((8 * n - 4 * sf + 44) / (4 * sf))) * 5 - 8


def symbol_error(sf, snr_db, rng, n):
    """Exact bin statistics of a de-chirped symbol. Returns the error flag and the bin distance."""
    m = 2 ** sf
    amp = np.sqrt(m * 10 ** (snr_db / 10))
    wrong = np.empty(n, bool)
    dist = np.zeros(n, int)
    for lo in range(0, n, 20000):
        k = min(20000, n - lo)
        # The largest of m-1 noise bins follows from one uniform draw, so no FFT is needed here.
        other = np.sqrt(-np.log(-np.expm1(np.log(rng.random(k)) / (m - 1))))
        own = np.abs(amp + (rng.standard_normal(k) + 1j * rng.standard_normal(k)) / np.sqrt(2))
        w = other > own
        wrong[lo:lo + k] = w
        dist[lo:lo + k] = np.where(w, rng.integers(1, m, k), 0)
    return wrong, dist


def waveform_check(sf, snr_db, rng, n=6000):
    """Same error rate from full chirps, noise and FFTs."""
    m = 2 ** sf
    k = np.arange(m)
    up = np.exp(1j * np.pi * (k * k / m - k))
    s = rng.integers(0, m, n)
    x = up[(k + s[:, None]) % m]
    noise = (rng.standard_normal((n, m)) + 1j * rng.standard_normal((n, m))) * np.sqrt(10 ** (-snr_db / 10) / 2)
    spectrum = np.abs(np.fft.fft((x + noise) * np.conj(up), axis=1))
    clean = np.abs(np.fft.fft(x * np.conj(up), axis=1)).argmax(1)
    return float(np.mean(spectrum.argmax(1) != clean))


def packet_error(sf, snr_db, rng, n=PACKETS):
    ns = payload_symbols(sf)
    pay = symbol_error(sf, snr_db, rng, n * ns)[0].reshape(n, ns).any(1)
    w, d = symbol_error(sf, snr_db, rng, n * 8)
    header = ((w & (d > 2) & (d < 2 ** sf - 2)).reshape(n, 8).sum(1) >= 2)
    return float(np.mean(pay | header))


def path_loss(d):
    lam = 299792458 / FREQ
    brk = 4 * np.pi * H_NODE * H_GATEWAY / lam
    free = 20 * np.log10(4 * np.pi * d / lam)
    two = 40 * np.log10(d) - 20 * np.log10(H_NODE * H_GATEWAY)
    canopy = 1.33 * (FREQ / 1e9) ** 0.284 * 50 ** 0.588
    return np.where(d <= brk, free, two), canopy


def main():
    rng = np.random.default_rng(865)
    res = {"provenance": "SIMULATION, ideal synchronisation, additive white Gaussian noise", "hardware": "NOT_TESTED",
           "assumed_noise_figure_db": NOISE_FIGURE, "frame_bytes": FRAME, "packets_per_point": PACKETS, "sf": {}}
    fig, ax = plt.subplots(1, 2, figsize=(7.2, 2.9))
    dist = np.geomspace(100, 4000, 60)
    ground, canopy = path_loss(dist)
    for sf, centre, color in ((7, -7.5, "#1b6ca8"), (10, -15.0, "#c0504d")):
        snr = np.arange(centre - 4, centre + 4.01, 0.25)
        per = np.array([packet_error(sf, s, rng) for s in snr])
        level = lambda q: float(np.interp(-q, -per, snr))
        check = centre - 1.5
        fast = float(symbol_error(sf, check, rng, 200000)[0].mean())
        shadow = rng.normal(0, 6, 4000)
        block = {"symbols_after_the_header_block": payload_symbols(sf), "snr_db_at_10_percent_loss": round(level(.1), 2), "snr_db_at_1_percent_loss": round(level(.01), 2),
                 "power_dbm_at_10_percent_loss": round(float(FLOOR + level(.1)), 1), "power_dbm_at_1_percent_loss": round(float(FLOOR + level(.01)), 1),
                 "datasheet_sensitivity_dbm": {7: -124.5, 10: -132.0}[sf],
                 "waveform_check": {"snr_db": check, "symbol_error_fast": round(fast, 4), "symbol_error_waveform": round(waveform_check(sf, check, rng), 4)},
                 "loss_curve": [[float(s), round(float(p), 5)] for s, p in zip(snr, per)]}
        for name, extra, ls in (("open ground", 0, "-"), ("50 m canopy", canopy, "--")):
            rx = FIXED_DB - ground - extra
            ok = np.array([np.mean(1 - np.interp(p + shadow - FLOOR, snr, per, left=1, right=0)) for p in rx])
            block[f"distance_m_for_90_percent_delivery_{name.replace(' ', '_')}"] = int(round(np.interp(-0.9, -ok, dist)))
            ax[1].plot(dist, 100 * ok, ls, color=color, label=f"SF{sf}, {name}")
        res["sf"][str(sf)] = block
        ax[0].semilogy(FLOOR + snr, np.maximum(per, 1e-4), "o-", ms=2.5, lw=1, color=color, label=f"SF{sf}")
        ax[0].axvline(block["datasheet_sensitivity_dbm"], color=color, ls=":", lw=1)
    ax[0].set(xlabel="Received power (dBm)", ylabel="Packet loss (simulated)", ylim=(5e-4, 1.2))
    ax[1].set(xlabel="Distance (m)", ylabel="Delivery (%, simulated)", xscale="log", ylim=(0, 102))
    ax[1].axhline(90, color="0.6", lw=0.8)
    for a in ax:
        a.legend(fontsize=7, frameon=False); a.grid(alpha=.25)
    fig.tight_layout(); fig.savefig(HERE / "results/lora_reception.png", dpi=200)
    (HERE / "results/lora_reception.json").write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    for sf, b in res["sf"].items():
        print(sf, {k: v for k, v in b.items() if k != "loss_curve"})


if __name__ == "__main__":
    main()
