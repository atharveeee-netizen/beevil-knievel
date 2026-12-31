"""
Draw the 1500 invented hives used in the conference paper's advisory-classifier section.
Every value is random. A score on these data says nothing about real colonies.

Run:  python paper/analysis/advisory_rf/build_dataset.py
"""
from pathlib import Path

import numpy as np
import pandas as pd

np.random.seed(42)

# Class definitions: 0 = Healthy, 1 = Swarming, 2 = Starvation, 3 = Queenless
n_samples = 1500
labels = np.random.choice([0, 1, 2, 3], size=n_samples, p=[0.70, 0.10, 0.10, 0.10])
df = pd.DataFrame({'label': labels})

# Empirical Parametric Distribution Generators grounded in academic literature:
# - Brood Core Temp: Healthy is tightly thermoregulated at 34.5 +/- 0.5 °C (Southwick & Heldmaier, 1987).
#   Starvation drops below 30 °C as clustering fails.
def assign_temp(row):
    if row['label'] == 0:
        return float(np.random.normal(34.5, 0.5))
    elif row['label'] == 2:
        return float(np.random.normal(25.0, 3.0))
    else:
        return float(np.random.normal(34.0, 1.0))

# - Acoustic Peak Frequency:
#   Healthy ventilation: 100-180 Hz.
#   Pre-swarm piping / flight prep: 200-400 Hz spike (Ferrari et al., 2008).
#   Queenless distress piping: 450-750 Hz elevated harmonics.
def assign_audio(row):
    if row['label'] == 1:
        return float(np.random.normal(350.0, 40.0))
    elif row['label'] == 3:
        return float(np.random.normal(550.0, 50.0))
    else:
        return float(np.random.normal(150.0, 30.0))

# - CO2 Respiration Concentration:
#   Normal brood respiration: 600-1000 ppm.
#   Active swarming respiration: >2000 ppm.
def assign_co2(row):
    if row['label'] == 1:
        return float(np.random.normal(2500.0, 300.0))
    elif row['label'] == 0:
        return float(np.random.normal(800.0, 150.0))
    else:
        return float(np.random.normal(700.0, 100.0))

# - Total Hive Weight:
#   Nominal healthy colony with honey supers: 25.0 +/- 5.0 kg.
#   Starvation / abandoned hive: < 10.0 kg.
def assign_weight(row):
    if row['label'] == 2:
        return float(max(0.5, np.random.normal(5.0, 1.5)))
    else:
        return float(max(5.0, np.random.normal(25.0, 5.0)))

df['temp_celcius'] = df.apply(assign_temp, axis=1)
df['audio_peak_hz'] = df.apply(assign_audio, axis=1)
df['co2_ppm'] = df.apply(assign_co2, axis=1)
df['weight_kg'] = df.apply(assign_weight, axis=1)

if __name__ == "__main__":
    out = Path(__file__).with_name("synthetic_hives.csv")
    df.to_csv(out, index=False)
    print(f"{len(df)} invented hives -> {out.name}")
