"""Numeric conversion shared by the selected reporting-location CSV processors."""

from __future__ import annotations

import numpy as np
import pandas as pd


def parse_reporting_numbers(values: pd.Series, *, column: str, allow_missing: bool = True) -> pd.Series:
    """Parse reporting-location measurements as signed float64 values.

    Parameters
    ----------
    values : pandas.Series
        Source measurement cells in their original units.
    column : str
        Source column label for error messages.
    allow_missing : bool, optional
        Allow missing cells and missing-value sentinels.

    Returns
    -------
    pandas.Series
        Measurements stored as float64 with original index, sign and units. Blank
        values, ten asterisks and -99999 are represented as NaN.

    Raises
    ------
    ValueError
        If a value contains unexpected text or a nonfinite number, or if
        missing values are present with allow_missing=False.

    Examples
    --------
    >>> import pandas as pd
    >>> from ryan_tuflow.processors.tuflow.reporting_location_helpers import parse_reporting_numbers
    >>> values = pd.Series(["-2.5", "-99999", "**********"])
    >>> parsed = parse_reporting_numbers(values, column="Flow")
    >>> float(parsed.iloc[0])
    -2.5
    >>> parsed.isna().tolist()
    [False, True, True]
    """
    raw = values.astype("string").str.strip()
    missing = raw.isna() | raw.isin(["", "**********"])
    parsed = pd.to_numeric(raw.where(~missing), errors="coerce").astype("float64")
    invalid = ~missing & ~np.isfinite(parsed)
    if invalid.any():
        msg = f"Invalid or nonfinite numeric values in reporting-location column {column!r}."
        raise ValueError(msg)

    parsed = parsed.mask(parsed.eq(-99999.0))
    if not allow_missing and parsed.isna().any():
        msg = f"Missing values are not permitted in reporting-point column {column!r}."
        raise ValueError(msg)
    return parsed
