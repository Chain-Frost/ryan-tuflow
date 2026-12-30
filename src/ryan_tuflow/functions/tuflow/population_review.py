"""Match planned peak rows to explicit launch evidence before summary statistics."""

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from itertools import pairwise
from math import isfinite
from numbers import Real
from pathlib import Path

from pandas import DataFrame
from ryan_core.functions.file_verification import hash_file, snapshot_file, snapshot_is_unchanged

from ..tlf_ensemble_inventory import log_finished


@dataclass(frozen=True, order=True)
class PeakKey:
    """One reporting obligation. Run ID includes event, scenario and variant."""

    run: str
    location: str
    quantity: str

    def __post_init__(self) -> None:
        """Require nonblank keys without surrounding whitespace."""
        for label in (self.run, self.location, self.quantity):
            if not label or label.strip() != label:
                msg = "Expected nonblank run, location and quantity"
                raise ValueError(msg)


@dataclass(frozen=True)
class Attempt:
    """One launch from a frozen run history, in increasing sequence per run."""

    run: str
    reference: str
    sequence: int
    log: Path
    exit_code: int | None


@dataclass(frozen=True)
class Receipt:
    """Result identified at production time, independently of the current scan."""

    attempt: str
    path: Path
    sha256: str


@dataclass(frozen=True)
class PopulationPlan:
    """Use the complete attempt history and one required row per unique peak key."""

    reference: str
    required: tuple[PeakKey, ...]
    attempts: tuple[Attempt, ...]
    receipts: tuple[Receipt, ...]

    def latest(self) -> dict[str, Attempt]:
        """Reject ambiguous attempt and requirement identities before selecting retries."""
        if not self.reference.strip() or not self.required or len(set(self.required)) != len(self.required):
            msg = "Supply a plan reference and a nonempty unique peak schedule"
            raise ValueError(msg)
        refs: set[str] = set()
        orders: set[tuple[str, int]] = set()
        logs: set[Path] = set()
        selected: dict[str, Attempt] = {}
        for attempt in self.attempts:
            key = (attempt.run, attempt.sequence)
            if (
                not attempt.reference.strip()
                or not attempt.run.strip()
                or attempt.reference in refs
                or type(attempt.sequence) is not int
                or attempt.sequence < 1
                or key in orders
                or attempt.log.absolute() in logs
            ):
                msg = "Ambiguous launch reference, sequence or log path"
                raise ValueError(msg)
            refs.add(attempt.reference)
            orders.add(key)
            logs.add(attempt.log.absolute())
            if attempt.run not in selected or attempt.sequence > selected[attempt.run].sequence:
                selected[attempt.run] = attempt
        return selected


def attempt_problem(attempt: Attempt | None) -> str | None:
    """Check the identity and completion evidence of a launch.

    Parameters
    ----------
    attempt : Attempt or None
        Selected launch from the frozen history, or None if no launch exists.
        Completion requires an integer zero exit code and a readable log with
        a case-insensitive run-name match and a stable finish marker.

    Returns
    -------
    str or None
        First blocking reason, or None if the launch meets the evidence checks.

    Examples
    --------
    >>> from ryan_tuflow.functions.tuflow.population_review import attempt_problem
    >>> attempt_problem(None)
    'No attempt'
    """
    if attempt is None:
        return "No attempt"
    if type(attempt.exit_code) is not int or attempt.exit_code != 0:
        return "Failed or unverified exit"
    if attempt.log.name.casefold() != f"{attempt.run}.tlf".casefold():
        return "Log identity mismatch"
    try:
        if log_finished(attempt.log):
            return None
    except OSError:
        return "Unreadable log"
    return "No stable finish marker"


def _digest(path: Path) -> str | None:
    try:
        before = snapshot_file(path)
        digest = hash_file(path).hex()
        return digest if snapshot_is_unchanged(before) else None
    except OSError:
        return None


def _observed(peaks: DataFrame) -> dict[PeakKey, list[tuple[Path, object]]]:
    observed: dict[PeakKey, list[tuple[Path, object]]] = defaultdict(list)
    columns = ["internalName", "Location", "Type", "path", "AbsMax"]
    if not peaks.empty:
        if not peaks.columns.is_unique or not set(columns).issubset(peaks.columns):
            msg = f"Expected unique raw peak columns including {columns}"
            raise ValueError(msg)
        for run, location, quantity, source, value in peaks[columns].itertuples(index=False, name=None):
            observed[PeakKey(run, location, quantity)].append((Path(source).absolute(), value))
    return observed


def _check_result(
    path: Path, value: object, receipt: Receipt | None, attempt: Attempt | None, digests: dict[Path, str | None]
) -> list[str]:
    issues: list[str] = []
    if isinstance(value, bool) or not isinstance(value, Real) or not isfinite(value) or value < 0:
        issues.append("Invalid peak")
    if not receipt or not attempt or receipt.attempt != attempt.reference:
        issues.append("Missing or stale attempt link")
    if receipt is None:
        return issues
    if path not in digests:
        digests[path] = _digest(path)
    if digests[path] != receipt.sha256.lower():
        issues.append("Unverified result bytes")
    return issues


def population_table(plan: PopulationPlan, peaks: DataFrame) -> DataFrame:
    """Reconcile raw peak rows with the required population and launch evidence.

    Parameters
    ----------
    plan : PopulationPlan
        Nonempty required schedule, complete launch ledger and independently
        retained result receipts for the same scope. The highest launch
        sequence per run supplies the completion evidence. Receipts identify
        the producing attempt, result path and expected SHA-256 digest.
    peaks : pandas.DataFrame
        Raw observations before filtering or aggregation across runs. A
        nonempty frame requires unique columns internalName, Location, Type,
        path and AbsMax. AbsMax must be a finite nonnegative real peak magnitude.

    Returns
    -------
    pandas.DataFrame
        Ledger retaining expected keys, unexpected keys and duplicate rows.
        Missing results have placeholders and unplanned launches have their
        own rows. The ledger reports attempt and producer references, log,
        exit code, result locator and digests, with a review_status of Matched
        or Hold and the hold reasons. Matched records meet population and
        file identity checks.

    Raises
    ------
    ValueError
        If the required keys or launch identities are ambiguous, receipt
        paths repeat, or the raw peak schema or key labels are invalid.
    """
    selected = plan.latest()
    problems = {run: attempt_problem(attempt) for run, attempt in selected.items()}
    evidence: dict[Path, Receipt] = {}
    for receipt in plan.receipts:
        path = receipt.path.absolute()
        if path in evidence:
            msg = "Ambiguous result path in receipts"
            raise ValueError(msg)
        evidence[path] = receipt
    observed = _observed(peaks)
    rows: list[dict[str, object]] = []
    required = set(plan.required)
    digests: dict[Path, str | None] = {}
    for key in sorted(required | observed.keys()):
        attempt = selected.get(key.run)
        problem = problems.get(key.run, "No attempt")
        reasons = [problem] if problem else []
        if key not in required:
            reasons.append("Unplanned result")
        entries = observed.get(key, [])
        if not entries:
            reasons.append("Missing result")
        elif len(entries) > 1:
            reasons.append("Duplicate result")
        for path, value in entries or [(None, None)]:
            issues = reasons.copy()
            receipt = evidence.get(path) if path else None
            if path:
                issues.extend(_check_result(path, value, receipt, attempt, digests))
            rows.append(
                {
                    "plan_ref": plan.reference,
                    "result_run": key.run,
                    "result_location": key.location,
                    "result_quantity": key.quantity,
                    "attempt_ref": attempt.reference if attempt else None,
                    "producer": receipt.attempt if receipt else None,
                    "evidence_ref": str(attempt.log) if attempt else None,
                    "exit_code": attempt.exit_code if attempt else None,
                    "expected_sha256": receipt.sha256 if receipt else None,
                    "locator": str(path) if path else None,
                    "sha256": digests.get(path) if path else None,
                    "review_status": "Hold" if issues else "Matched",
                    "reason": "; ".join(issues) or None,
                }
            )
    for run in sorted(selected.keys() - {key.run for key in required | observed.keys()}):
        rows.append(
            {
                **dict.fromkeys(rows[0]),
                "plan_ref": plan.reference,
                "result_run": run,
                "attempt_ref": selected[run].reference,
                "review_status": "Hold",
                "reason": "Unplanned launch",
            }
        )
    return DataFrame(rows, dtype=object)


def require_population(plan: PopulationPlan, peaks: DataFrame) -> None:
    """Require every peak and launch to satisfy the population review.

    Parameters
    ----------
    plan : PopulationPlan
        Required peak schedule, launch ledger and archived result receipts.
    peaks : pandas.DataFrame
        Raw peak observations accepted by population_table.

    Raises
    ------
    ValueError
        If the schedule or evidence is invalid or the ledger contains Hold
        rows. In the latter case the message gives their count and first
        affected run and reason.

    See Also
    --------
    population_table : Build the complete population and evidence ledger.
    """
    checks = population_table(plan, peaks)
    held = checks.loc[checks["review_status"].eq("Hold")]
    if not held.empty:
        row = held.iloc[0]
        msg = f"Population hold ({len(held)} rows): {row['result_run']} - {row['reason']}"
        raise ValueError(msg)


def event_order_table(
    plan: PopulationPlan,
    peaks: DataFrame,
    *,
    aep_percent: Mapping[str, float],
    scenario: str,
    duration_min: int,
    unit: str,
) -> DataFrame:
    """Screen adjacent design events within a verified population.

    Parameters
    ----------
    plan : PopulationPlan
        Plan requiring one row per run for a common location and quantity.
        Supply a single scenario, duration, variant and peak selection rule
        across the cohort.
    peaks : pandas.DataFrame
        Matched raw AbsMax observations in a common quantity and unit.
    aep_percent : mapping of str to float
        One distinct annual exceedance probability per planned run,
        expressed as a percentage in (0, 100]. At least two runs are required.
        Run IDs are opaque and the probabilities are supplied independently.
    scenario : str
        Nonblank scenario label for the common cohort.
    duration_min : int
        Positive integer design duration in minutes.
    unit : str
        Nonblank source unit for the peak magnitudes and their differences.

    Returns
    -------
    pandas.DataFrame
        One row per adjacent pair sorted from more frequent to rarer events.
        The signed difference is the rarer peak minus the more frequent peak.
        Labels Reversal, Tie and Increase correspond to negative, zero and
        positive differences, respectively. A reversal flags an event pair
        for review and preserves the source peaks.

    Raises
    ------
    ValueError
        If the cohort, duration, labels or probabilities are invalid or the
        population evidence check blocks any observation.

    Notes
    -----
    Use adopted design events with comparable probabilities and consistent
    selection criteria. EY, ARI and individual temporal patterns require
    separate treatment.
    """
    if not scenario.strip() or not unit.strip() or type(duration_min) is not int or duration_min <= 0:
        msg = "Supply scenario, unit and positive integer duration in minutes"
        raise ValueError(msg)
    keys = {key.run: key for key in plan.required}
    if (
        len(keys) < 2
        or len(keys) != len(plan.required)
        or len({(key.location, key.quantity) for key in plan.required}) != 1
        or keys.keys() != aep_percent.keys()
    ):
        msg = "Expected one location and quantity with at least two runs and exactly one AEP per planned run"
        raise ValueError(msg)
    if any(type(p) not in (int, float) or not 0 < p <= 100 for p in aep_percent.values()):
        msg = "Expected numeric AEP percentages in (0, 100]"
        raise ValueError(msg)
    if len(set(aep_percent.values())) != len(keys):
        msg = "Duplicate AEP within design cohort"
        raise ValueError(msg)
    require_population(plan, peaks)
    values = dict(zip(peaks["internalName"].tolist(), peaks["AbsMax"].tolist(), strict=True))
    rows: list[dict[str, object]] = []
    for frequent, rare in pairwise(sorted(keys, key=aep_percent.__getitem__, reverse=True)):
        first, second = values[frequent], values[rare]
        rows.append(
            {
                "plan_ref": plan.reference,
                "result_scenario": scenario,
                "duration_min": duration_min,
                "result_location": keys[frequent].location,
                "result_quantity": keys[frequent].quantity,
                "result_unit": unit,
                "frequent_run": frequent,
                "rare_run": rare,
                "frequent_aep_pct": aep_percent[frequent],
                "rare_aep_pct": aep_percent[rare],
                "frequent_peak": first,
                "rare_peak": second,
                "peak_change": second - first,
                "event_order": "Reversal" if second < first else "Tie" if second == first else "Increase",
            }
        )
    return DataFrame(rows, dtype=object)
