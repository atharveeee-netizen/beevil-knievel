"""
Shared band arithmetic for the MSPB hive microphone.

The recorder stores 16 bins from 122 to 580 Hz, in decibels. Five of the eight
project bands contain at least one bin. The other three (30-100, 750-1200 and
1200-2000 Hz) lie outside the recorded range and carry no data.

relative_bands() subtracts the mean of the five measured bands, so adding the
same gain in decibels to every bin leaves the features unchanged.

floor_filled_bands() is the earlier version, kept for comparison only. It holds
the three empty bands at a constant and subtracts the mean of all eight. A gain
of g dB then moves the measured bands by 3g/8 and the empty ones by -5g/8, so
those features still carry loudness.
"""
from __future__ import annotations

import numpy as np

HZ_COLS = [
    "hz_122.0703125", "hz_152.587890625", "hz_183.10546875", "hz_213.623046875",
    "hz_244.140625", "hz_274.658203125", "hz_305.17578125", "hz_335.693359375",
    "hz_366.2109375", "hz_396.728515625", "hz_427.24609375", "hz_457.763671875",
    "hz_488.28125", "hz_518.798828125", "hz_549.31640625", "hz_579.833984375",
]
BAND_EDGES = [(30, 100), (100, 180), (180, 280), (280, 380),
              (380, 500), (500, 750), (750, 1200), (1200, 2000)]
FLOOR = 1e-7


def _bin_to_band() -> list[int]:
    out = []
    for name in HZ_COLS:
        f = float(name[3:])
        out.append(next(b for b, (lo, hi) in enumerate(BAND_EDGES) if lo <= f < hi))
    return out


BIN_TO_BAND = _bin_to_band()
MEASURED_BANDS = sorted(set(BIN_TO_BAND))
EMPTY_BANDS = [b for b in range(8) if b not in MEASURED_BANDS]


def band_levels(db: np.ndarray) -> np.ndarray:
    """Level of each measured band in dB: bins are summed as power, not as decibels."""
    power = 10.0 ** (np.asarray(db, float) / 10.0)
    idx = np.array(BIN_TO_BAND)
    return np.column_stack([10.0 * np.log10(power[:, idx == b].sum(axis=1))
                            for b in MEASURED_BANDS])


def overall_level(db: np.ndarray) -> np.ndarray:
    """Mean of the five band levels: the quantity that relative_bands() removes."""
    return band_levels(db).mean(axis=1)


def relative_bands(db: np.ndarray) -> np.ndarray:
    levels = band_levels(db)
    return levels - levels.mean(axis=1, keepdims=True)


def floor_filled_bands(db: np.ndarray) -> np.ndarray:
    power = 10.0 ** (np.asarray(db, float) / 10.0)
    idx = np.array(BIN_TO_BAND)
    full = np.full((len(power), 8), FLOOR)
    for b in MEASURED_BANDS:
        full[:, b] = power[:, idx == b].sum(axis=1)
    level = 10.0 * np.log10(full + FLOOR)
    return level - level.mean(axis=1, keepdims=True)
