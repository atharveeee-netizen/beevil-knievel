"""
Write every number, table and figure of the sensors paper from paper_q1/results/sensor_study.json.
Nothing in the paper's results is typed by hand.   Run:  python -m paper_q1.sensor_paper
"""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
RESULT = ROOT / "paper_q1" / "results" / "sensor_study.json"
OUT = ROOT / "paper_q1" / "manuscript_leakage"
MODELS = ["logistic", "forest", "boosting", "mlp", "svm"]
INK, BLUE, ORANGE, GREEN, GREY = "#222222", "#1b6ca8", "#d1701c", "#3a7d44", "#8a8a8a"


def f2(x):
    return f"{x:.2f}"


def ci(v, d=2):
    return f"{v['ci95'][0]:.{d}f} to {v['ci95'][1]:.{d}f}"


def signed(x, d=3):
    return ("$-$" if round(x, d) < 0 else "$+$") + f"{abs(x):.{d}f}"


def signed_ci(v, d=3):
    return f"{signed(v['ci95'][0], d)} to {signed(v['ci95'][1], d)}"


def macros(d):
    i, r, l = d["inspections"], d["readings"], d["levels"]
    S, C, G = i["scores"]["hive"], i["contrasts"], i["gain_error"]
    m = {}
    for key, name in (("climate", "Climate"), ("climate_bands", "Both"), ("round", "Season"), ("floor8", "Leaky"),
                      ("bands", "Bands"), ("bins", "Bins"), ("level", "Level"), ("climate_round", "ClimateSeason")):
        for q, short in (("macro_f1", "F"), ("auroc", "A"), ("auroc_same_round", "S")):
            v = S[key]["median"][q]
            m[name + short], m[name + short + "ci"] = f2(v["value"]), ci(v)
    add = C["climate_bands_minus_climate"]
    m["AddA"], m["AddAci"] = signed(add["median"]["auroc"]["value"]), signed_ci(add["median"]["auroc"])
    m["AddF"], m["AddFci"] = signed(add["median"]["macro_f1"]["value"]), signed_ci(add["median"]["macro_f1"])
    vals = [add[k]["auroc"]["value"] for k in MODELS]
    m["AddAlo"], m["AddAhi"] = signed(min(vals)), signed(max(vals))
    m["AddACrossZero"] = str(sum(add[k]["auroc"]["ci95"][0] <= 0 <= add[k]["auroc"]["ci95"][1] for k in MODELS))
    m["SeasonOverBands"], m["SeasonOverBandsci"] = f2(C["round_minus_bands"]["median"]["macro_f1"]["value"]), ci(C["round_minus_bands"]["median"]["macro_f1"])
    m["LeakCost"], m["LeakCostci"] = f2(C["floor8_minus_bands"]["median"]["macro_f1"]["value"]), ci(C["floor8_minus_bands"]["median"]["macro_f1"])
    ex = [C["random_minus_hive"][s]["median"]["macro_f1"]["value"] for s in ("climate", "climate_bands", "bins", "bands")]
    m["RandomGapLo"], m["RandomGapHi"] = f"{min(ex):.3f}", f"{max(ex):.3f}"
    for lab, name in (("0", "Zero"), ("3", "Three"), ("6", "Six"), ("uniform3", "Datasheet")):
        for s, n in (("bins", "Bins"), ("floor8", "Leaky")):
            m[f"Gain{n}{name}"] = f2(G[s][lab]["median"])
    meta = i["metadata"]
    m.update(N=str(meta["n_inspections"]), Hives=str(meta["n_hives"]), Strong=str(meta["n_strong"]), Weak=str(meta["n_weak"]),
             Majority=f2(meta["majority_macro_f1"]), Changing=str(meta["hives_changing_class"]), Boot=f"{meta['bootstrap']:,}".replace(",", "\\,"))
    t = l["telemetry_counts"]
    th = lambda n: f"{n:,}".replace(",", "\\,")
    m.update(FileRows=th(t["rows_in_file"]), Repeats=th(t["repeated_readings_dropped"]), RepeatPct=f"{100 * t['repeated_readings_dropped'] / t['rows_in_file']:.0f}",
             Interval=f"{t['median_interval_min']:.0f}", StepSensors=str(l["sensors_with_a_step"]), Steps=str(l["steps"]), StepMax=f"{l['largest_step_db']:.0f}")
    R = r["results"]
    best = max(R["stored_random"], key=lambda k: R["stored_random"][k]["accuracy"]["value"])
    assert best == "forest"
    for k, n in (("stored_random", "Stored"), ("unique_random", "Unique"), ("unique_hive", "Held"), ("average_hive", "Average"), ("one_per_window_random", "One")):
        m["Row" + n], m["Row" + n + "ci"] = f"{100 * R[k][best]['accuracy']['value']:.1f}", ci({"ci95": [100 * x for x in R[k][best]["accuracy"]["ci95"]]}, 1)
        m["RowN" + n] = th(r["n_rows"][k])
    one = i["single_split"]
    for s, n in (("climate", "Climate"), ("bands", "Bands"), ("bins", "Bins"), ("round", "Season")):
        m["Other" + n] = f2(one["other_apiary"][s]["median_macro_f1"])
    m["FlipOne"], m["FlipTwo"] = (f"{100 * i['label_flip_rate_by_count_sd'][k]:.0f}" for k in ("1", "2"))
    (OUT / "numbers.tex").write_text("% Written by paper_q1/sensor_paper.py. Do not edit.\n" +
                                     "".join(f"\\newcommand{{\\n{k}}}{{{v}}}\n" for k, v in m.items()), encoding="utf-8", newline="\n")
    return m


def tables(d):
    i, r = d["inspections"], d["readings"]
    rows = []
    months = {"06": "Jun", "07": "Jul", "08": "Aug"}
    for x in i["per_round"]:
        a, b = x["date"], x["last_date"]
        when = f"{int(a[8:])}" + ("" if a == b else f" to {int(b[8:])}") + f" {months[a[5:7]]}"
        rows.append(f"{x['round']} & {when} & {x['inspections']} & {x['weak']} & {100 * x['weak'] / x['inspections']:.0f}\\\\")
    t = i["metadata"]
    (OUT / "table_rounds.tex").write_text("\\begin{tabular}{@{}cccrr@{}}\\toprule\nRound & Dates (2020) & Inspections & Weak & Weak (\\%)\\\\\\midrule\n" +
        "\n".join(rows) + f"\n\\midrule All & & {t['n_inspections']} & {t['n_weak']} & {100 * t['n_weak'] / t['n_inspections']:.0f}\\\\\\bottomrule\n\\end{{tabular}}\n", encoding="utf-8", newline="\n")
    names = [("climate", "Temperature and humidity"), ("climate_bands", "\\quad + sound, gain removed"), ("climate_round", "\\quad + inspection round"),
             ("round", "Inspection round only"), ("floor8", "Sound, eight-band version"), ("bins", "Sound, 16 bins in dB"),
             ("bands", "Sound, gain removed"), ("level", "Sound level only")]
    body = []
    for k, n in names:
        v = i["scores"]["hive"][k]["median"]
        body.append(f"{n} & {t['feature_counts'][k]} & " + " & ".join(f"{f2(v[q]['value'])} ({ci(v[q])})" if not (k == "round" and q == "auroc_same_round") else "0.50 (by design)"
                                                                     for q in ("macro_f1", "auroc", "auroc_same_round")) + "\\\\")
        if k in ("climate_round", "round"):
            body.append("\\midrule")
    (OUT / "table_scores.tex").write_text("\\begin{tabular}{@{}lcccc@{}}\\toprule\nInputs & Features & Macro F1 & AUROC & AUROC, same round\\\\\\midrule\n" +
        "\n".join(body) + f"\n\\midrule Always ``strong'' & 0 & {f2(t['majority_macro_f1'])} & 0.50 & 0.50\\\\\\bottomrule\n\\end{{tabular}}\n", encoding="utf-8", newline="\n")
    lab = [("stored_random", "Random split, file as stored"), ("unique_random", "Repeated rows removed"), ("one_per_window_random", "One reading per inspection"),
           ("unique_hive", "All readings, whole hives held out"), ("average_hive", "Mean and s.d. per inspection, hives held out")]
    body = [f"{n} & " + f"{r['n_rows'][k]:,}".replace(",", "\\,") + " & " + " & ".join(f"{100 * r['results'][k][m]['accuracy']['value']:.1f}" for m in ("logistic", "forest", "extra_trees", "boosting")) + "\\\\" for k, n in lab]
    (OUT / "table_readings.tex").write_text("\\begin{tabular}{@{}lrcccc@{}}\\toprule\n & & \\multicolumn{4}{c}{Accuracy (\\%)}\\\\\\cmidrule(l){3-6}\nTest & Rows & Logistic & Forest & Extra trees & Boosting\\\\\\midrule\n" +
        "\n".join(body) + "\n\\bottomrule\n\\end{tabular}\n", encoding="utf-8", newline="\n")


def style():
    plt.rcParams.update({"font.family": "serif", "font.serif": ["Times New Roman", "DejaVu Serif"], "font.size": 8, "axes.linewidth": 0.6, "axes.spines.top": False,
                         "axes.spines.right": False, "xtick.major.width": 0.6, "ytick.major.width": 0.6, "legend.frameon": False, "pdf.fonttype": 42})


def save(fig, name):
    fig.savefig(OUT / "figures" / f"{name}.pdf", bbox_inches="tight", pad_inches=0.02)
    fig.savefig(OUT / "figures" / f"{name}.png", dpi=300, bbox_inches="tight", pad_inches=0.02)
    plt.close(fig)


def fig_steps(d):
    fig, ax = plt.subplots(2, 1, figsize=(3.45, 2.7), sharex=True, gridspec_kw={"height_ratios": [2, 1], "hspace": 0.12})
    for (tag, v), c, name in zip(d["levels"]["traces"].items(), (BLUE, ORANGE, GREEN), "ABC"):
        day = np.array(v["day"], "datetime64[D]")
        full = np.arange(day[0], day[-1] + 1)
        for a, key in ((ax[0], "level_db"), (ax[1], "temperature_c")):
            y = np.full(len(full), np.nan)
            y[(day - day[0]).astype(int)] = v[key]
            a.plot(full, y, color=c, lw=1.1, label=f"Hive {name}")
    ax[0].set_ylabel("Sound level (dB)")
    ax[1].set_ylabel("Brood (\N{DEGREE SIGN}C)"); ax[1].set_ylim(30, 38)
    ax[1].xaxis.set_major_locator(mdates.DayLocator(bymonthday=(10, 25))); ax[1].xaxis.set_major_formatter(mdates.DateFormatter("%d %b"))
    ax[0].legend(ncol=3, fontsize=6.5, loc="lower center", bbox_to_anchor=(0.5, 1.0), columnspacing=1, handlelength=1.4)
    fig.align_ylabels(ax)
    save(fig, "fig_level_steps")


def fig_gain(d):
    g, s = d["inspections"]["gain_error"], d["inspections"]["scores"]["hive"]
    x = [0, 1, 2, 3, 4, 5, 6]
    fig, ax = plt.subplots(figsize=(3.45, 2.35))
    ax.axvspan(0, 3 / np.sqrt(3), color="#e9eef3", lw=0)
    ax.text(0.06, 0.832, "INMP441\ndata sheet", fontsize=6.3, color=GREY, va="top")
    ax.axhline(s["round"]["median"]["macro_f1"]["value"], color=GREY, lw=0.9, ls=(0, (4, 2)))
    ax.text(6.05, s["round"]["median"]["macro_f1"]["value"] + 0.004, "season only", ha="right", fontsize=7, color=GREY)
    for k, c, mk, lab, dy in (("floor8", ORANGE, "s", "eight-band version", 0.012), ("bins", BLUE, "o", "16 bins in dB", -0.014), ("bands", GREEN, "^", "gain removed", 0.008)):
        y = [g[k][str(v)]["median"] for v in x]
        ax.plot(x, y, color=c, marker=mk, ms=3.5, lw=1.1)
        at = {"floor8": 3.6, "bins": 1.9, "bands": 0.1}[k]
        ax.text(at, np.interp(at, x, y) + dy, lab, color=c, fontsize=7, ha="right" if k == "bins" else "left")
    ax.set(xlabel="Gain error between microphones, standard deviation (dB)", ylabel="Macro F1, unseen hives", xlim=(-0.1, 6.1), ylim=(0.64, 0.84))
    save(fig, "fig_gain")


def fig_splits(d):
    i, r = d["inspections"], d["readings"]["results"]
    fig, ax = plt.subplots(1, 2, figsize=(3.45, 2.0), gridspec_kw={"width_ratios": [1.15, 1], "wspace": 0.75})

    def dots(a, rows):
        for y, (lab, rnd, held) in enumerate(rows[::-1]):
            for v, c, mk, off in ((rnd, ORANGE, "s", 0.13), (held, BLUE, "o", -0.13)):
                a.plot(v["ci95"], [y + off] * 2, color=c, lw=1)
                a.plot(v["value"], y + off, mk, color=c, ms=3.8)
        a.set_yticks(range(len(rows)), [x[0] for x in rows[::-1]], fontsize=7)
        a.set_ylim(-0.6, len(rows) - 0.4); a.tick_params(axis="y", length=0); a.grid(axis="x", alpha=0.25, lw=0.5)
    dots(ax[0], [(n, i["scores"]["random"][k]["median"]["macro_f1"], i["scores"]["hive"][k]["median"]["macro_f1"])
                 for k, n in (("climate", "Climate"), ("climate_bands", "Climate\n+ sound"), ("bins", "16 bins"), ("bands", "Gain\nremoved"))])
    dots(ax[1], [(n, r["unique_random"][k]["accuracy"], r["unique_hive"][k]["accuracy"])
                 for k, n in (("forest", "Forest"), ("extra_trees", "Extra\ntrees"), ("boosting", "Boosting"), ("logistic", "Logistic"))])
    ax[0].set_xlabel("Macro F1"); ax[1].set_xlabel("Accuracy")
    ax[0].set_title("(a) per inspection", fontsize=7.5); ax[1].set_title("(b) per reading", fontsize=7.5)
    h = [plt.Line2D([], [], color=ORANGE, marker="s", ms=3.8, lw=1), plt.Line2D([], [], color=BLUE, marker="o", ms=3.8, lw=1)]
    fig.legend(h, ["random split", "unseen hives"], ncol=2, fontsize=7, loc="upper center", bbox_to_anchor=(0.5, 1.1))
    save(fig, "fig_splits")


def main():
    d = json.loads(RESULT.read_text(encoding="utf-8"))
    (OUT / "figures").mkdir(parents=True, exist_ok=True)
    m = macros(d)
    tables(d)
    style()
    fig_steps(d); fig_gain(d); fig_splits(d)
    print(f"  [OK] {len(m)} numbers, 3 tables, 3 figures -> {OUT.relative_to(ROOT)}")
    return m


if __name__ == "__main__":
    main()
