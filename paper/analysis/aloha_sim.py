"""Periodic unslotted ALOHA. All nodes in range, one SF, independent channels.
A burst survives capture only if it beats the summed power of ALL contenders
that overlap any part of it. This conservative rule ignores preamble timing.
"""
import json
from pathlib import Path
import sys
import numpy as np
from scipy.stats import t as student

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from paper_q1.link_budget_eval import compute_lora_airtime_ms

PERIOD_S, HORIZON_S, JITTER = 300., 86400., .1
OUT = ROOT / "paper/results/aloha_sim.json"


def resolve(starts, power, channels, airtime_s, capture_db=None):
    """Time intervals are half-open. Return one Boolean per transmission."""
    ok = np.zeros(len(starts), bool)
    for channel in np.unique(channels):
        ix = np.flatnonzero(channels == channel)
        order = ix[np.argsort(starts[ix])]
        s, p = starts[order], power[order]
        lo = np.searchsorted(s, s - airtime_s, side="right")
        hi = np.searchsorted(s, s + airtime_s, side="left")
        alone = hi - lo == 1
        if capture_db is None:
            ok[order] = alone
        else:
            prefix = np.r_[0., np.cumsum(p)]
            interference = prefix[hi] - prefix[lo] - p
            ok[order] = alone | (p >= interference * 10**(capture_db/10))
    return ok


def simulate(n_nodes, airtime_s, channels=1, capture_db=None, shadow_sigma_db=0.,
             radius_m=300., jitter=JITTER, seed=0, horizon_s=HORIZON_S, period_s=PERIOD_S):
    """Per-node PDR over complete reporting periods, plus unscored guard periods."""
    if (n_nodes < 1 or channels < 1 or radius_m < 20 or shadow_sigma_db < 0
            or not 0 <= jitter < .5 or not 0 < airtime_s < period_s*(1-2*jitter)
            or horizon_s < period_s or horizon_s % period_s):
        raise ValueError("Invalid network or horizon. Use whole periods without self-overlap.")
    rng = np.random.default_rng(seed)
    reports = int(horizon_s / period_s)
    phase = rng.uniform(0, period_s, (n_nodes, 1))
    # Score the central reports only. Include traffic from adjacent periods.
    starts = phase + period_s*(np.arange(-1, reports+1) +
                              rng.uniform(-jitter, jitter, (n_nodes, reports+2)))
    chan = rng.integers(0, channels, starts.size)
    dist = np.maximum(radius_m*np.sqrt(rng.random(n_nodes)), 20.)
    loss = 40*np.log10(dist) - 20*np.log10(.5*4.) + rng.normal(0, shadow_sigma_db, n_nodes)
    power = np.repeat(10**(-loss/10), reports+2)
    ok = resolve(starts.ravel(), power, chan, airtime_s, capture_db)
    return ok.reshape(starts.shape)[:, 1:-1].mean(axis=1)


def analytic(n_nodes, airtime_s, channels=1, period_s=PERIOD_S):
    return float(np.exp(-2*(n_nodes-1)*airtime_s/(channels*period_s)))


def pdr_stats(n_nodes, airtime_s, replicates=12, **kw):
    if replicates < 2:
        raise ValueError("At least two independent networks needed for interval")
    runs = np.stack([simulate(n_nodes, airtime_s, seed=1000*n_nodes+r, **kw)
                     for r in range(replicates)])
    means = runs.mean(axis=1)
    half = student.ppf(.975, replicates-1)*means.std(ddof=1)/np.sqrt(replicates)
    return dict(pdr_mean=float(means.mean()), pdr_ci95_halfwidth=float(half),
                worst_decile_node_pdr=float(np.percentile(runs, 10)),
                nodes_below_90pct=float((runs < .90).mean()),
                nodes_zero_delivery=float((runs == 0).mean()))


def plot(rows):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(1, 2, figsize=(7.1, 2.8), sharey=True, layout="constrained")
    for ax, mode in zip(axes, ("SF7", "SF10")):
        r = [x for x in rows if x["mode"] == mode and x["channels"] == 1]
        xs = [x["nodes"] for x in r]
        ax.plot(xs, [100*x["analytic_pdr"] for x in r], color="0.35", ls="--", label="ALOHA formula")
        for key, color, label in [("no_capture", "#bf5600", "No capture"),
                                  ("capture_6dB_shadowing_6dB", "#00676d", "Capture + shadowing")]:
            ax.errorbar(xs, [100*x[key]["pdr_mean"] for x in r],
                        yerr=[100*x[key]["pdr_ci95_halfwidth"] for x in r],
                        color=color, marker="o", ms=3, capsize=2, label=label)
        ax.plot(xs, [100*x[key]["worst_decile_node_pdr"] for x in r],
                color=color, ls=":", label="Capture + shadowing, P10")
        ax.set(title=mode+"   /   one channel", xlabel="Nodes", ylim=(40,102))
        ax.spines[["top","right"]].set_visible(False)
        ax.grid(axis="y", alpha=.2)
    axes[0].set_ylabel("Delivery (%)")
    axes[0].legend(frameon=False, loc="lower left", fontsize=8)
    dest = ROOT / "paper/figs"
    dest.mkdir(exist_ok=True)
    fig.savefig(dest/"fig_aloha.png", dpi=240)
    fig.savefig(dest/"fig_aloha.pdf", metadata={"CreationDate": None})
    plt.close(fig)


def main():
    modes = {"SF7": (7,36), "SF10": (10,36), "SF7 (33-byte frame v1)": (7,33)}
    scenarios = {"no_capture": {}, "capture_6dB": dict(capture_db=6.),
                 "capture_6dB_shadowing_6dB": dict(capture_db=6., shadow_sigma_db=6.)}
    grid = [5,10,15,20,21,25,30,40,60,100,200]
    rows, capacities = [], {}
    for mode, (sf, size) in modes.items():
        ms = compute_lora_airtime_ms(sf, 125., size)
        air = ms/1000
        for c in (1,3):
            block = []
            for n in grid:
                row = dict(mode=mode, airtime_ms=ms, channels=c, nodes=n,
                           analytic_pdr=analytic(n, air, c))
                for label, kwargs in scenarios.items():
                    row[label] = pdr_stats(n, air, channels=c, **kwargs)
                block.append(row)
            rows.extend(block)
            # Monte Carlo means need not be monotone. Do not bisect noisy point estimates.
            capacities[f"{mode} / {c}ch"] = {
                "analytic_max": int(1+np.floor(-np.log(.99)*c*PERIOD_S/(2*air))),
                "largest_tested_mean_ge_99pct": {
                    key: max((x["nodes"] for x in block if x[key]["pdr_mean"] >= .99), default=None)
                    for key in scenarios}}
    runs = {str(j): pdr_stats(60, compute_lora_airtime_ms(7)/1000, jitter=j, replicates=48)
            for j in (0., JITTER)}
    result = dict(provenance="SIMULATION", grid=rows, capacity=capacities,
                  scope="MAC only, all nodes covered, one SF. Three channels require parallel receivers.",
                  parameters=dict(period_s=PERIOD_S, horizon_s=HORIZON_S, jitter=JITTER,
                                  replicates=12, seed="1000*N + replicate, zero based",
                                  radius_m=300, min_distance_m=20, heights_m=[.5,4],
                                  ci="95% Student interval on independent network means",
                                  distribution="P10 and fractions pooled across node-runs"),
                  persistent_collisions_sf7_60_nodes_1ch=dict(replicates=48, by_jitter=runs))
    OUT.parent.mkdir(exist_ok=True, parents=True)
    OUT.write_text(json.dumps(result, indent=2, allow_nan=False)+"\n")
    import csv
    with OUT.with_name("aloha_nodes.csv").open("w", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(["mode","scenario","channels","nodes","seed","node_index","delivered","sent","pdr"])
        for row in rows:
            if row["nodes"] != 100 or row["mode"] not in ("SF7","SF10"):
                continue
            for key, kwargs in scenarios.items():
                for seed in range(100000,100012):
                    sent = int(HORIZON_S/PERIOD_S)
                    values = simulate(100,row["airtime_ms"]/1000,row["channels"],seed=seed,**kwargs)
                    for i,pdr in enumerate(values):
                        writer.writerow([row["mode"],key,row["channels"],100,seed,i,round(pdr*sent),sent,pdr])
    plot(rows)
    print(OUT, capacities, runs)


if __name__ == "__main__":
    main()
