"""Input-health rules shared by TUFLOW processors and PO quality assurance."""

from __future__ import annotations

__lazy_modules__ = ["numpy", "pandas"]

import csv
from pathlib import Path

import numpy as np
import pandas as pd
from pandas import Series


def is_water_level_measurement(name: str) -> bool:
    """Identify measurement names that use the dry water-level sentinel.

    Parameters
    ----------
    name : str
        Source quantity label, compared after case folding and removing
        nonalphanumeric characters.

    Returns
    -------
    bool
        True for H, HU, HD, US_H, DS_H and names containing 'water level'
        after normalisation.
    """
    normalized = "".join(char for char in name.casefold() if char.isalnum())
    return "waterlevel" in normalized or normalized in {"h", "hu", "hd", "ush", "dsh"}


def clean_hydraulic_samples(values: Series, *, measurement: str) -> tuple[Series, dict[str, int]]:
    """Parse hydraulic samples and count rejected readings.

    Parameters
    ----------
    values : pandas.Series
        Source readings in their original measurement units.
    measurement : str
        Measurement label used to recognise water levels.

    Returns
    -------
    numbers : pandas.Series
        Numeric samples in source order and units, with rejected values
        retained as missing entries.
    reasons : dict of str to int
        Nonzero rejected-sample counts by reason: missing, malformed_numeric,
        nonfinite or no_data.

    Notes
    -----
    Ten asterisks indicate no data. A value of -99999 is also no data
    for water levels. Finite signed discharges remain valid.

    Examples
    --------
    >>> readings = pd.Series(["-99999", "1.25", "**********"])
    >>> levels, reasons = clean_hydraulic_samples(readings, measurement="Water Level")
    >>> levels.isna().tolist()
    [True, False, True]
    >>> reasons
    {'no_data': 2}
    """
    numbers = pd.to_numeric(values, errors="coerce")
    finite = np.isfinite(numbers.to_numpy(dtype="float64", na_value=np.nan))
    is_level = is_water_level_measurement(measurement)
    # Normal finite solver output needs no allocation of stripped strings,
    # or rejection masks; retain an independent numeric series.
    if finite.all() and not values.isna().any() and (not is_level or not numbers.eq(-99999).any()):
        return numbers.copy(), {}

    text = values.astype("string").str.strip()
    missing = values.isna() | text.fillna("").eq("")
    asterisk = text.fillna("").eq("**********")
    nonfinite = pd.Series(~finite, index=values.index) & numbers.notna()
    malformed = numbers.isna() & ~missing & ~asterisk
    sentinel = numbers.eq(-99999).fillna(False) if is_level else pd.Series(False, index=values.index)
    no_data = asterisk | sentinel
    numbers = numbers.mask(nonfinite | no_data)
    reasons = {
        "missing": int(missing.sum()),
        "malformed_numeric": int(malformed.sum()),
        "nonfinite": int(nonfinite.sum()),
        "no_data": int(no_data.sum()),
    }
    return numbers, {reason: count for reason, count in reasons.items() if count}


def has_consistent_csv_widths(path: Path) -> bool:
    """Check that the source CSV records have a consistent field count.

    Parameters
    ----------
    path : pathlib.Path
        UTF-8 CSV file to check.

    Returns
    -------
    bool
        True when at least one record is present and all nonempty records
        have the same field count. False for an unreadable or malformed file.

    Notes
    -----
    Checks the raw source so truncated records can be distinguished
    from explicitly empty measurement cells.
    """
    try:
        with path.open(encoding="utf-8", newline="") as source:
            expected: int | None = None
            for row in csv.reader(source, strict=True):
                if not row:
                    continue
                if expected is None:
                    expected = len(row)
                elif len(row) != expected:
                    return False
            return expected is not None
    except (OSError, UnicodeError, csv.Error):
        return False
