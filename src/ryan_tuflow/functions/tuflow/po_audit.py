"""Experimental signed-flow integration along supplied coarse-model PO lines."""

from collections.abc import Iterable
from dataclasses import dataclass
from itertools import pairwise
from math import ceil, fsum, hypot, isfinite
from typing import Literal

from shapely.geometry import LineString

from .po_placement import SupportLocator, VectorSampler

VectorUnits = Literal["m/s", "m^2/s"]
Status = Literal["screened", "review_required", "unresolved"]


@dataclass(frozen=True, slots=True)
class AuditCriteria:
    """Quadrature spacing, hydraulic thresholds and optional off-end probe length."""

    max_step_m: float
    min_depth_m: float
    min_coverage: float
    significant_flow_m3s: float
    bypass_extension_m: float = 0.0
    max_probes: int = 10_000

    def __post_init__(self) -> None:
        """Validate spacing, thresholds and the total probe limit."""
        values = (
            self.max_step_m,
            self.min_depth_m,
            self.min_coverage,
            self.significant_flow_m3s,
            self.bypass_extension_m,
        )
        if (
            not all(map(isfinite, values))
            or self.max_step_m <= 0
            or self.min_depth_m < 0
            or not 0 < self.min_coverage <= 1
            or self.significant_flow_m3s < 0
            or self.bypass_extension_m < 0
            or type(self.max_probes) is not int
            or self.max_probes < 1
        ):
            msg = "Audit thresholds must be finite and in range, with positive spacing and an integer probe limit."
            raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class SectionProbe:
    """A midpoint and its weighted left-hand unit normal."""

    x: float
    y: float
    width_m: float
    normal_east_m: float
    normal_north_m: float


@dataclass(frozen=True, slots=True)
class SectionProbes:
    """Fixed quadrature locations for a line and its optional outward extensions."""

    section: tuple[SectionProbe, ...]
    before_start: tuple[SectionProbe, ...]
    after_end: tuple[SectionProbe, ...]


@dataclass(frozen=True, slots=True)
class FlowScreen:
    """Observed fluxes and coverage on the sampled part of a line."""

    length_m: float
    valid_length_m: float
    wet_length_m: float
    positive_m3s: float | None
    negative_m3s: float | None
    vector_activity_m3s: float | None
    wet_runs: int
    separated_by_dry: bool
    valid_faces: int | None
    wet_faces: int | None

    @property
    def coverage(self) -> float:
        """Return the length fraction with valid coincident hydraulic data."""
        return min(1.0, self.valid_length_m / self.length_m)

    def needs_resolution_review(self, min_wet_faces: int) -> bool | None:
        """Screen distinct wet supporting faces when the line has complete identified data and some wet support."""
        if type(min_wet_faces) is not int or min_wet_faces < 1:
            msg = "The minimum supporting face count must be a positive integer."
            raise ValueError(msg)
        if self.coverage < 1 - 1e-12 or not self.wet_faces:
            return None
        return self.wet_faces < min_wet_faces

    @property
    def net_m3s(self) -> float | None:
        """Return signed flux on the observed length with the vertex order unchanged."""
        if self.positive_m3s is None or self.negative_m3s is None:
            return None
        return self.positive_m3s + self.negative_m3s

    @property
    def gross_m3s(self) -> float | None:
        """Return absolute normal flux summed across both directions."""
        if self.positive_m3s is None or self.negative_m3s is None:
            return None
        return self.positive_m3s - self.negative_m3s

    @property
    def normal_fraction(self) -> float | None:
        """Return gross normal flux / integrated vector magnitude for orientation review."""
        gross = self.gross_m3s
        if gross is None or not self.vector_activity_m3s:
            return None
        return min(1.0, gross / self.vector_activity_m3s)


@dataclass(frozen=True, slots=True)
class AuditSnapshot:
    """One source timestep, including extensions measured separately."""

    time_hours: float
    section: FlowScreen
    before_start: FlowScreen | None
    after_end: FlowScreen | None


@dataclass(frozen=True, slots=True)
class AuditSummary:
    """Section results ranked by hydraulic activity and screened across the supplied times."""

    snapshots: tuple[AuditSnapshot, ...]
    representative: AuditSnapshot | None
    positive_times: tuple[float, ...]
    negative_times: tuple[float, ...]
    sign_change_observations: tuple[tuple[float, float], ...]
    status: Status
    warnings: tuple[str, ...]


def _segments(line: LineString) -> list[tuple[float, float, float, float, float]]:
    if line.is_empty or not line.is_valid or not line.is_simple or line.is_closed:
        msg = "The audit requires a valid, simple, open LineString."
        raise ValueError(msg)
    xy = [(float(row[0]), float(row[1])) for row in line.coords]
    segments: list[tuple[float, float, float, float, float]] = []
    for (x, y), (end_x, end_y) in pairwise(xy):
        dx, dy = end_x - x, end_y - y
        length = hypot(dx, dy)
        if not isfinite(length):
            msg = "Audit line coordinates and segment lengths must be finite."
            raise ValueError(msg)
        if length:
            segments.append((x, y, dx / length, dy / length, length))
    if not segments:
        msg = "Audit lines must contain a positive-length segment."
        raise ValueError(msg)
    return segments


def _probe_segment(
    x: float, y: float, east: float, north: float, length: float, count: int
) -> tuple[SectionProbe, ...]:
    width = length / count
    return tuple(
        SectionProbe(x + (i + 0.5) * width * east, y + (i + 0.5) * width * north, width, -north * width, east * width)
        for i in range(count)
    )


def prepare_section(line: LineString, criteria: AuditCriteria) -> SectionProbes:
    """Place midpoint probes along an oriented section and optional extensions.

    Parameters
    ----------
    line : shapely.geometry.LineString
        Valid, simple, open line in a projected metre CRS, with x east and
        y north. Supply vertices in the order that defines the positive
        left-hand normal. Only x and y coordinates are used.
    criteria : AuditCriteria
        Maximum step and optional extension length in metres, and the
        total probe limit across the section and both extensions.

    Returns
    -------
    SectionProbes
        Probes in vertex order for the section and any extensions. Each
        nonzero segment is divided into equal intervals no wider than the
        maximum step. Each probe stores the midpoint and the left-hand
        unit normal multiplied by the interval width in metres.

    Raises
    ------
    ValueError
        The line is unsuitable, a segment has nonfinite length or the
        required number of probes exceeds the configured limit.

    Examples
    --------
    >>> from shapely.geometry import LineString
    >>> from ryan_tuflow.functions.tuflow.po_audit import AuditCriteria, prepare_section
    >>> rules = AuditCriteria(max_step_m=2, min_depth_m=0, min_coverage=1, significant_flow_m3s=0)
    >>> probes = prepare_section(LineString([(0, 0), (4, 0)]), rules)
    >>> [(probe.x, probe.width_m, probe.normal_north_m) for probe in probes.section]
    [(1.0, 2.0, 2.0), (3.0, 2.0, 2.0)]
    """
    segments = _segments(line)
    start_x, start_y, start_e, start_n, _ = segments[0]
    end_x, end_y, end_e, end_n, end_length = segments[-1]
    extension = criteria.bypass_extension_m
    # Count before allocating locations, including probes on the optional extensions.
    ratios = [segment[-1] / criteria.max_step_m for segment in segments]
    ratio = extension / criteria.max_step_m
    if max(*ratios, ratio) > criteria.max_probes:
        msg = "The line and extensions exceed the configured audit probe limit."
        raise ValueError(msg)
    counts = [max(1, ceil(value)) for value in ratios]
    extra_count = max(1, ceil(ratio)) if extension else 0
    if sum(counts) + 2 * extra_count > criteria.max_probes:
        msg = "The line and extensions exceed the configured audit probe limit."
        raise ValueError(msg)
    section = tuple(
        probe for segment, count in zip(segments, counts, strict=True) for probe in _probe_segment(*segment, count)
    )
    before = after = ()
    if extra_count:
        before = _probe_segment(
            start_x - start_e * extension, start_y - start_n * extension, start_e, start_n, extension, extra_count
        )
        after = _probe_segment(
            end_x + end_e * end_length, end_y + end_n * end_length, end_e, end_n, extension, extra_count
        )
    return SectionProbes(section, before, after)


def _read_probes(
    probes: tuple[SectionProbe, ...],
    sample: VectorSampler,
    support_id: SupportLocator | None,
    vector_units: VectorUnits,
    min_depth_m: float,
) -> FlowScreen:
    valid: list[float] = []
    wet: list[float] = []
    normal: list[float] = []
    magnitude: list[float] = []
    wet_flags: list[bool | None] = []
    valid_faces: set[int] = set()
    wet_faces: set[int] = set()
    identified = support_id is not None
    for probe in probes:
        vec = sample(probe.x, probe.y)
        if vec is None or vec[2] < 0 or not all(map(isfinite, vec)):
            wet_flags.append(None)
            continue
        east, north, depth = vec
        valid.append(probe.width_m)
        face = support_id(probe.x, probe.y) if support_id is not None else None
        if face is not None:
            valid_faces.add(face)
        else:
            identified = False
        is_wet = depth > min_depth_m
        wet_flags.append(is_wet)
        if not is_wet:
            continue
        wet.append(probe.width_m)
        if face is not None:
            wet_faces.add(face)
        factor = depth if vector_units == "m/s" else 1.0
        activity = hypot(east, north) * probe.width_m * factor
        flux = (east * probe.normal_east_m + north * probe.normal_north_m) * factor
        if not isfinite(activity) or not isfinite(flux):
            msg = "Audit flux overflowed. Check the source values and model units."
            raise ValueError(msg)
        magnitude.append(activity)
        normal.append(0.0 if abs(flux) <= 1e-12 * activity else flux)
    known = [flag for flag in wet_flags if flag is not None]
    runs = sum(flag is True and prev is not True for prev, flag in zip([None, *wet_flags], wet_flags, strict=False))
    separated = sum(flag and not prev for prev, flag in zip([False, *known], known, strict=False)) > 1
    return FlowScreen(
        fsum(probe.width_m for probe in probes),
        fsum(valid),
        fsum(wet),
        fsum(value for value in normal if value > 0) if valid else None,
        fsum(value for value in normal if value < 0) if valid else None,
        fsum(magnitude) if valid else None,
        runs,
        separated,
        len(valid_faces) if identified else None,
        len(wet_faces) if identified else None,
    )


def sample_section(
    probes: SectionProbes,
    *,
    time_hours: float,
    sample: VectorSampler,
    vector_units: VectorUnits,
    criteria: AuditCriteria,
    support_id: SupportLocator | None = None,
) -> AuditSnapshot:
    """Estimate signed discharge across the observed section at one native time.

    Parameters
    ----------
    probes : SectionProbes
        Probes for the section and any extensions, prepared in the source
        model's projected metre coordinates.
    time_hours : float
        Finite native source time in hours, on the same clock as other samples
        used in a summary.
    sample : VectorSampler
        Callable receiving x and y in metres and returning east and north
        components with coincident depth in metres, or None for missing data.
        Negative depth and nonfinite samples also count as missing.
    vector_units : {"m/s", "m^2/s"}
        Velocity or unit discharge, respectively.
    criteria : AuditCriteria
        Depth threshold in metres. A sample contributes flow only when its
        depth is strictly above this threshold.
    support_id : SupportLocator or None, optional
        Callable returning a supplying face ID or None for a probe. Face
        counts are available only if each valid probe has an identified face.

    Returns
    -------
    AuditSnapshot
        Lengths in metres and observed flows in m³/s for the section and,
        separately, its extensions. Zero flow with valid support is distinct
        from missing flow when no probes were valid.

    Raises
    ------
    ValueError
        The time or vector units are invalid, the section is empty or a
        calculated probe flux or activity overflows.

    Notes
    -----
    Each wet midpoint contributes its normal unit discharge times interval
    width. Velocity is converted to unit discharge by multiplying by depth.
    Projection onto the left-hand normal makes the sign depend on vertex order.
    Normal fluxes within 1e-12 times local vector activity are treated as zero.
    Valid length measures coverage without extrapolating across missing probes.

    Examples
    --------
    >>> from shapely.geometry import LineString
    >>> from ryan_tuflow.functions.tuflow.po_audit import AuditCriteria, prepare_section, sample_section
    >>> rules = AuditCriteria(max_step_m=1, min_depth_m=0, min_coverage=1, significant_flow_m3s=0)
    >>> probes = prepare_section(LineString([(0, 0), (2, 0)]), rules)
    >>> snapshot = sample_section(
    ...     probes, time_hours=0, sample=lambda x, y: (0, 2, 3), vector_units="m/s", criteria=rules,
    ... )
    >>> snapshot.section.net_m3s
    12.0
    """
    if not isfinite(time_hours) or vector_units not in ("m/s", "m^2/s") or not probes.section:
        msg = "Audit sampling requires a finite time, supported SI vector units and prepared section probes."
        raise ValueError(msg)
    depth = criteria.min_depth_m
    return AuditSnapshot(
        time_hours,
        _read_probes(probes.section, sample, support_id, vector_units, depth),
        _read_probes(probes.before_start, sample, support_id, vector_units, depth) if probes.before_start else None,
        _read_probes(probes.after_end, sample, support_id, vector_units, depth) if probes.after_end else None,
    )


def _audit_warnings(snapshots: tuple[AuditSnapshot, ...], criteria: AuditCriteria) -> Iterable[str]:
    if any(snap.section.coverage < criteria.min_coverage for snap in snapshots):
        yield "incomplete_section_coverage"
    if any(snap.section.separated_by_dry for snap in snapshots):
        yield "separated_wet_paths"
    cutoff = criteria.significant_flow_m3s
    if any(
        (snap.section.positive_m3s or 0) > cutoff and (snap.section.negative_m3s or 0) < -cutoff for snap in snapshots
    ):
        yield "opposing_normal_flow"
    extensions = [extension for snap in snapshots for extension in (snap.before_start, snap.after_end) if extension]
    if any(extension.coverage < criteria.min_coverage for extension in extensions):
        yield "incomplete_bypass_probe_coverage"
    if any((extension.gross_m3s or 0) > cutoff for extension in extensions):
        yield "off_end_normal_flow_review_bypass"


def summarize_section(snapshots: Iterable[AuditSnapshot], criteria: AuditCriteria) -> AuditSummary:
    """Select the covered gross-flow peak and summarize observed flow directions.

    Parameters
    ----------
    snapshots : iterable of AuditSnapshot
        At least one observation for the same oriented section, with unique
        finite native times in hours on a common source clock.
    criteria : AuditCriteria
        Minimum valid-length fraction for a snapshot to be eligible and
        significance threshold in m³/s for normal flow.

    Returns
    -------
    AuditSummary
        Snapshots in chronological order, with the earliest eligible maximum
        gross normal discharge as the representative. Positive and negative
        times are eligible observations whose net flow exceeds the threshold
        in the respective direction. A reversal is recorded as the pair of
        successive significant times with opposing signs. The status is
        unresolved if no snapshot is eligible, review_required if eligible
        snapshots exist and any warning applies, or screened otherwise.

    Raises
    ------
    ValueError
        The input is empty or times are repeated or nonfinite.

    Notes
    -----
    Gross flow sums both normal directions by magnitude. A reversal interval
    brackets observations in the supplied record, with no interpolation of
    reversal time. Warnings include coverage, separated wet paths, opposing
    flow and possible off-end flow on extensions. Use this experimental
    screening with independent hydraulic evidence.

    Examples
    --------
    >>> from shapely.geometry import LineString
    >>> from ryan_tuflow.functions.tuflow.po_audit import (
    ...     AuditCriteria, prepare_section, sample_section, summarize_section,
    ... )
    >>> rules = AuditCriteria(max_step_m=1, min_depth_m=0, min_coverage=1, significant_flow_m3s=0.5)
    >>> probes = prepare_section(LineString([(0, 0), (2, 0)]), rules)
    >>> positive = sample_section(
    ...     probes, time_hours=1, sample=lambda x, y: (0, 1, 1), vector_units="m^2/s", criteria=rules,
    ... )
    >>> negative = sample_section(
    ...     probes, time_hours=2, sample=lambda x, y: (0, -1, 1), vector_units="m^2/s", criteria=rules,
    ... )
    >>> summary = summarize_section([negative, positive], rules)
    >>> summary.representative.time_hours, summary.sign_change_observations
    (1, ((1, 2),))
    """
    ordered = tuple(sorted(snapshots, key=lambda snapshot: snapshot.time_hours))
    times = {snap.time_hours for snap in ordered}
    if not ordered or len(times) != len(ordered) or not all(map(isfinite, times)):
        msg = "Each section must include at least one snapshot with unique finite times."
        raise ValueError(msg)
    eligible = [snap for snap in ordered if snap.section.coverage >= criteria.min_coverage]
    representative = max(eligible, key=lambda snap: snap.section.gross_m3s or 0.0, default=None)
    cutoff = criteria.significant_flow_m3s
    positive = tuple(snap.time_hours for snap in eligible if (snap.section.net_m3s or 0) > cutoff)
    negative = tuple(snap.time_hours for snap in eligible if (snap.section.net_m3s or 0) < -cutoff)
    directions = sorted([(time, False) for time in negative] + [(time, True) for time in positive])
    observed_changes = tuple((first[0], second[0]) for first, second in pairwise(directions) if first[1] != second[1])
    warnings = tuple(_audit_warnings(ordered, criteria))
    if negative:
        warnings += ("negative_flow_relative_to_line_order",)
    if observed_changes:
        warnings += ("observed_temporal_flow_reversal",)
    if representative is None or (representative.section.gross_m3s or 0) <= cutoff:
        warnings += ("insufficient_sampled_hydraulic_activity",)
    status: Status = "unresolved" if representative is None else "review_required" if warnings else "screened"
    return AuditSummary(ordered, representative, positive, negative, observed_changes, status, warnings)
