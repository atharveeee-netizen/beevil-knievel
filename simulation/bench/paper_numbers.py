"""Write the node paper's numbers from simulation/bench/results.  Run: python -m simulation.bench.paper_numbers"""
import json
from pathlib import Path

HERE = Path(__file__).parent
OUT = HERE.parents[1] / "paper_q1" / "manuscript" / "sim_numbers.tex"


def main():
    r = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in (HERE / "results").glob("*.json")}
    a, m, l, b, t = r["brood_alarm"], r["mcu_cycles"], r["lora_reception"]["sf"], r["battery_life"]["policies"], r["temperature_calibration"]["sensors"]
    new, old = a["test"]["node_alarm"], a["test"]["fixed_baseline"]
    k = {x["what"].split(",")[0].split(":")[0]: x["ms_at_64_MHz"] for x in m["kernels"]}
    fft = k["512-point real FFT alone"]
    share = m["processor_share_for_continuous_audio_percent"]
    n = {
        "AlarmHives": a["hives"]["test"], "AlarmFalse": new["false_alarms"]["alarms_per_hive_30_days"], "AlarmOn": new["false_alarms"]["percent_of_time_on"],
        "OldFalse": old["false_alarms"]["alarms_per_hive_30_days"], "OldOn": round(old["false_alarms"]["percent_of_time_on"]),
        "StepOnePct": round(new["added_cooling"]["step_1C"]["detected_within_24h_percent"]), "StepOneDelay": new["added_cooling"]["step_1C"]["median_delay_h"],
        "StepTwoDelay": new["added_cooling"]["step_2C"]["median_delay_h"], "RampPct": round(new["added_cooling"]["ramp_0.1C_per_h"]["detected_within_24h_percent"]),
        "RampDelay": new["added_cooling"]["ramp_0.1C_per_h"]["median_delay_h"], "QuietNew": new["added_cooling"]["dead_colony_goes_quiet"], "QuietOld": old["added_cooling"]["dead_colony_goes_quiet"],
        "FftLo": f"{fft[0]:.2f}", "FftHi": f"{fft[1]:.2f}", "ShareLo": f"{share[0]:.0f}", "ShareHi": f"{share[1]:.0f}",
        "PerTenSeven": l["7"]["power_dbm_at_10_percent_loss"], "PerOneSeven": l["7"]["power_dbm_at_1_percent_loss"], "PerOneTen": l["10"]["power_dbm_at_1_percent_loss"],
        "OpenKm": f"{l['7']['distance_m_for_90_percent_delivery_open_ground'] / 1000:.1f}", "CanopyKm": f"{l['7']['distance_m_for_90_percent_delivery_50_m_canopy'] / 1000:.1f}",
        "LifeFiveLo": b["CO2 every 5 min"]["days_90_percent_range"][0], "LifeFiveHi": b["CO2 every 5 min"]["days_90_percent_range"][1],
        "LifeNoLo": b["no CO2 sensor"]["days_90_percent_range"][0], "LifeNoHi": b["no CO2 sensor"]["days_90_percent_range"][1],
        "CalBefore": f"{t['DS18B20']['error_95_percent_c_before']:.2f}", "CalAfter": f"{t['DS18B20']['error_95_percent_c_after']:.2f}",
    }
    OUT.write_text("% Written by simulation/bench/paper_numbers.py. Do not edit.\n" + "".join(f"\\newcommand{{\\s{k}}}{{{str(v).replace('-', '$-$')}}}\n" for k, v in n.items()), encoding="utf-8", newline="\n")
    print(f"{len(n)} numbers -> {OUT.name}")


if __name__ == "__main__":
    main()
