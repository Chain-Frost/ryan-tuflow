"""Check identities independently of finite hydraulic values in one duration group."""

from collections import Counter
from collections.abc import Sequence
from itertools import repeat
from re import fullmatch

import pandas as pd

from ...classes.tuflow_string_classes import TuflowStringParser


def tp_identity(value: object, fallback: object = None) -> str | None:
    """Resolve one temporal-pattern identity.

    Parameters
    ----------
    value : object
        Primary source label or a standard numeric temporal-pattern ID.
    fallback : object, optional
        Secondary label consulted when the primary value is missing.

    Returns
    -------
    str or None
        Canonical TP## for standard labels, stripped text for custom IDs,
        or None if neither value supplies an identity.

    Examples
    --------
    >>> tp_identity('2.0')
    'TP02'
    >>> tp_identity('Custom-02', 2)
    'Custom-02'
    """
    text = str(value).strip()
    if text.casefold() in {"", "none", "nan", "<na>", "nat"}:
        return tp_identity(fallback) if fallback is not None else None
    if fullmatch(r"(?:[Tt][Pp]\s*)?[0-9]{1,2}(?:\.0+)?", text):
        return TuflowStringParser.normalize_tp_label(text)
    # A project may use its own event IDs. Never extract arbitrary embedded digits.
    return text


def tp_row_identity(row: pd.Series) -> str | None:
    """Read the temporal-pattern identity from one source row.

    Parameters
    ----------
    row : pandas.Series
        Source row containing optional tp_text and tp_numeric fields.

    Returns
    -------
    str or None
        Identity derived from tp_text, with tp_numeric as a fallback.
        Returns None when neither field supplies an identity.
    """
    return tp_identity(row.get("tp_text"), row.get("tp_numeric"))


def fill_missing_tp_labels(rows: pd.DataFrame) -> None:
    """Fill missing temporal-pattern text on the supplied rows in place.

    Parameters
    ----------
    rows : pandas.DataFrame
        Selected source rows. Use tp_numeric to fill missing tp_text values
        with canonical labels, preserving existing source spelling.

    Notes
    -----
    The frame is modified when at least one missing label can be filled.
    """
    if "tp_numeric" not in rows or rows.empty:
        return
    labels: list[str | None] = rows["tp_text"].tolist() if "tp_text" in rows else [None for _ in rows.index]
    changed = False
    for index, raw in enumerate(labels):
        if tp_identity(raw) is None and (label := tp_identity(rows["tp_numeric"].iloc[index])) is not None:
            labels[index] = label
            changed = True
    if changed:
        rows["tp_text"] = pd.Series(labels, index=rows.index)


def tp_schedule(expected_tps: Sequence[str] | None) -> frozenset[str] | None:
    """Validate and normalise the expected temporal-pattern schedule.

    Parameters
    ----------
    expected_tps : sequence of str or None
        Independent sequence of expected temporal-pattern IDs, or None
        when no schedule has been supplied.

    Returns
    -------
    frozenset of str or None
        Set of normalised temporal-pattern IDs, or None if the schedule
        was omitted.

    Raises
    ------
    ValueError
        If the schedule is a string or contains no IDs, blank entries or
        duplicate normalised identities.
    """
    if expected_tps is None:
        return None
    labels = frozenset(label for value in expected_tps if (label := tp_identity(value)))
    if isinstance(expected_tps, str) or not labels or len(labels) != len(expected_tps):
        msg = "Supply a nonempty sequence of distinct, nonblank expected TP IDs"
        raise ValueError(msg)
    return labels


def tp_membership(group: pd.DataFrame, plan: frozenset[str] | None) -> dict[str, object]:
    """Compare source temporal-pattern identities with the schedule.

    Parameters
    ----------
    group : pandas.DataFrame
        Rows within one duration and event cohort, including rows whose
        hydraulic values will later be excluded.
    plan : frozenset of str or None
        Normalised expected IDs or None for an unverified schedule.

    Returns
    -------
    dict of str to object
        Total row count, distinct identity count, status and warning text.
        The status is WARNING for missing IDs, duplicates or schedule
        discrepancies, MATCHED for complete membership against a plan, and
        UNCHECKED when the plan is absent and there are no ID warnings.
    """
    text = group.get("tp_text", repeat(None, len(group)))
    numeric = group.get("tp_numeric", repeat(None, len(group)))
    counts = Counter(
        label for raw, fallback in zip(text, numeric, strict=True) if (label := tp_identity(raw, fallback))
    )
    absent = len(group) - counts.total()
    warnings: list[str] = []
    if absent:
        warnings.append(f"{absent} without TP ID")
    duplicates = sorted(label for label, count in counts.items() if count > 1)
    if duplicates:
        warnings.append("duplicate " + ", ".join(duplicates))
    if plan is not None:
        if missing := sorted(plan - counts.keys()):
            warnings.append("missing " + ", ".join(missing))
        if extra := sorted(counts.keys() - plan):
            warnings.append("unexpected " + ", ".join(extra))
    return {
        "count_total": len(group),
        "count_distinct_TP": len(counts),
        "tp_membership_status": "WARNING" if warnings else ("UNCHECKED" if plan is None else "MATCHED"),
        "tp_membership_warning": "; ".join(warnings),
    }


def tp_duration_warnings(group: pd.DataFrame) -> list[str]:
    """List temporal-pattern membership warnings by duration.

    Parameters
    ----------
    group : pandas.DataFrame
        Duration summaries with optional duration_text and
        tp_membership_warning columns.

    Returns
    -------
    list of str
        Nonempty warnings in row order, prefixed by duration_text or the
        label 'unknown duration' when the duration column is absent.
    """
    if "tp_membership_warning" not in group:
        return []
    durations = group.get("duration_text", pd.Series("unknown duration", index=group.index))
    return [
        f"{duration}: {warning}"
        for duration, warning in zip(durations, group["tp_membership_warning"], strict=True)
        if pd.notna(warning) and warning
    ]


def attach_tp_coverage(duration_rows: pd.DataFrame, result: pd.DataFrame, group_columns: list[str]) -> pd.DataFrame:
    """Attach temporal-pattern coverage across all durations in each cohort.

    Parameters
    ----------
    duration_rows : pandas.DataFrame
        Duration summaries with cohort keys and membership status and
        warning fields.
    result : pandas.DataFrame
        Governing rows keyed by the same cohort columns.
    group_columns : list of str
        Column names that identify the event cohort.

    Returns
    -------
    pandas.DataFrame
        Governing rows with coverage status and warning text joined on
        cohort keys. Coverage is WARNING for any duration warning, MATCHED
        when all durations match, and UNCHECKED otherwise.

    Notes
    -----
    Returns the supplied result directly when empty, already annotated,
    or when no duration membership status is available.
    """
    if result.empty or "tp_coverage_status" in result or "tp_membership_status" not in duration_rows:
        return result
    coverage: list[dict[str, object]] = []
    for key, group in duration_rows.groupby(group_columns, observed=True, dropna=False):
        warnings = tp_duration_warnings(group)
        matched = group["tp_membership_status"].eq("MATCHED").all()
        coverage.append(
            {
                **dict(zip(group_columns, key, strict=True)),
                "tp_coverage_status": "WARNING" if warnings else ("MATCHED" if matched else "UNCHECKED"),
                "tp_coverage_warning": "; ".join(warnings),
            }
        )
    return result.merge(pd.DataFrame(coverage), on=group_columns, how="left", validate="many_to_one")
