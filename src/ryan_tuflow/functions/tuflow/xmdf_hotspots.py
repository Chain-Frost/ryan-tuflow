"""Time-aligned XMDF vertex diagnostics without raster-cell assumptions.

XMDF results are mesh-vertex surfaces; no raster footprint or solver-event time
is inferred from the coordinates and output timestamps.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, cast

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from .hourly_dt_hotspots import near_limit_threshold

REQUIRED_DATASETS: tuple[str, ...] = ("Nu", "Nc", "Nd")
_OPTIONAL_DATASETS: tuple[str, ...] = ("dt", "depth", "velocity", "water_level")
_DATASET_ALIASES: Mapping[str, tuple[str, ...]] = {
    "Nu": ("nu", "courant", "courant number", "velocity number", "courant no hpc"),
    "Nc": ("nc", "celerity", "celerity number", "shallow wave celerity number", "wave celerity no hpc"),
    "Nd": ("nd", "diffusion", "diffusion number", "diffusion no hpc"),
    "dt": ("dt", "timestep", "time step", "minimum timestep", "minimum dt"),
    "depth": ("depth", "d"),
    "velocity": ("velocity", "v", "scalar velocity"),
    "water_level": ("water level", "water surface elevation", "h"),
}


class XmdfReader(Protocol):
    """Narrow adapter for PyTUFLOW XMDF surfaces and stored-time access."""

    def data_types(self, filter_by: str | None = None) -> list[str]:
        """List names of available temporal result datasets."""
        ...

    def stored_times(self, data_type: str) -> list[float]:
        """Return native stored output times in hours."""
        ...

    def surface(self, data_type: str, time: float) -> pd.DataFrame:
        """Read one vertex surface at the supplied output time."""
        ...

    def clear_cache(self) -> None:
        """Release cached surfaces."""
        ...


class _RawPyTuflowMesh(Protocol):
    """The small PyMesh driver surface needed to avoid synthesized times and cache growth."""

    def data_types(self) -> list[str]: ...
    def translate_data_type(self, data_type: str) -> tuple[str, ...]: ...
    def times(self, data_type: str) -> NDArray[np.float64]: ...
    def clear_cache(self) -> None: ...


class PyTuflowXmdfReader:
    """Use PyTUFLOW exclusively for XMDF decoding, through one guarded native driver bridge."""

    def __init__(self, path: Path, twodm: Path | None = None) -> None:
        from pytuflow import XMDF

        self._reader = XMDF(path, driver="h5py") if twodm is None else XMDF(path, twodm=twodm, driver="h5py")
        native = getattr(self._reader, "_driver", None)
        driver_methods = ("data_types", "translate_data_type", "times", "clear_cache")
        if not all(callable(getattr(native, name, None)) for name in driver_methods):
            message = "PyTUFLOW XMDF driver does not expose temporal datasets, stored times and cache eviction"
            raise RuntimeError(message)
        self._native = cast("_RawPyTuflowMesh", native)

    def data_types(self, filter_by: str | None = None) -> list[str]:
        # The native list keeps non-temporal group qualifiers that the public names can conflate.
        """List temporal result names, optionally filtering the public type list."""
        temporal = {name.lower() for name in self._native.data_types() if "/" not in name}
        available = self._reader.data_types() if filter_by is None else self._reader.data_types(filter_by)
        return [name for name in available if name.lower() in temporal]

    def _require_temporal_type(self, data_type: str) -> None:
        translated = self._native.translate_data_type(data_type)
        if not translated or any("/" in name for name in translated):
            message = f"PyTUFLOW maps temporal XMDF dataset {data_type!r} to a different group: {translated}"
            raise ValueError(message)

    def stored_times(self, data_type: str) -> list[float]:
        """Read the actual per-dataset Times array from the native driver."""
        self._require_temporal_type(data_type)
        return [float(value) for value in self._native.times(data_type)]

    def surface(self, data_type: str, time: float) -> pd.DataFrame:
        """Read a temporal vertex surface at the supplied output time."""
        self._require_temporal_type(data_type)
        surface = self._reader.surface(data_type, time)
        if not isinstance(surface, pd.DataFrame):
            message = "PyTUFLOW XMDF surface did not return a pandas DataFrame"
            raise TypeError(message)
        return surface

    def clear_cache(self) -> None:
        # Unbounded PyMesh surface caches otherwise grow with every timestamp.
        """Release cached surfaces held by the native mesh driver."""
        self._native.clear_cache()


@dataclass(frozen=True, slots=True)
class XmdfVertexSurface:
    """Values, coordinates and active flags for one output type and time."""

    x: NDArray[np.float64]
    y: NDArray[np.float64]
    value: NDArray[np.float32]
    valid: NDArray[np.bool_]

    @property
    def size(self) -> int:
        """Return the number of vertices in the surface."""
        return int(self.value.size)


def _canonical_name(label: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", label.casefold()))


def resolve_xmdf_types(available: Sequence[str], overrides: Mapping[str, str] | None = None) -> dict[str, str]:
    """Map supported parameters to the available XMDF dataset names.

    Parameters
    ----------
    available : sequence of str
        Exact names of temporal XMDF source datasets.
    overrides : mapping of str to str or None, optional
        Explicit parameter-to-source mappings. Names are matched after
        case-folding and normalizing punctuation to separators.

    Returns
    -------
    dict of str to str
        Exact source names keyed by Nu, Nc and Nd, plus resolved optional
        dt, depth, velocity and water_level datasets.

    Raises
    ------
    ValueError
        If a required or explicitly requested dataset is unavailable, more
        than one dataset matches a parameter, or a source is reused.
    """
    result: dict[str, str] = {}
    normalized: dict[str, list[str]] = {}
    for name in available:
        normalized.setdefault(_canonical_name(name), []).append(name)
    for parameter in (*REQUIRED_DATASETS, *_OPTIONAL_DATASETS):
        explicit = overrides.get(parameter) if overrides else None
        if explicit is not None:
            matches = normalized.get(_canonical_name(explicit), [])
        else:
            matches = [
                value for alias in _DATASET_ALIASES[parameter] for value in normalized.get(_canonical_name(alias), [])
            ]
        distinct = list(dict.fromkeys(matches))
        if len(distinct) > 1:
            message = f"Ambiguous XMDF dataset for {parameter}: {distinct}; supply an explicit mapping"
            raise ValueError(message)
        if not distinct:
            if parameter in REQUIRED_DATASETS:
                message = f"Required XMDF dataset {parameter} is missing; available: {list(available)}"
                raise ValueError(message)
            if explicit is not None:
                message = f"Requested XMDF dataset {explicit!r} for {parameter} is missing"
                raise ValueError(message)
            continue
        result[parameter] = distinct[0]
    if len(set(result.values())) != len(result):
        message = "XMDF parameter types must map to distinct source datasets"
        raise ValueError(message)
    return result


def _validate_time_options(start_time_hr: float | None, end_time_hr: float | None, every: int) -> None:
    if every < 1:
        message = "time_stride must be at least 1"
        raise ValueError(message)
    if start_time_hr is not None and not np.isfinite(start_time_hr):
        message = "start_time_hr must be finite"
        raise ValueError(message)
    if end_time_hr is not None and not np.isfinite(end_time_hr):
        message = "end_time_hr must be finite"
        raise ValueError(message)
    if start_time_hr is not None and end_time_hr is not None and start_time_hr > end_time_hr:
        message = "start_time_hr must not exceed end_time_hr"
        raise ValueError(message)


def selected_xmdf_times(
    reader: XmdfReader,
    names: Mapping[str, str],
    *,
    start_time_hr: float | None,
    end_time_hr: float | None,
    every: int,
) -> tuple[float, ...]:
    """Select stored elapsed output times common to the selected XMDF datasets.

    Parameters
    ----------
    reader : XmdfReader
        Reader exposing the native per-dataset Times arrays in hours.
    names : mapping of str to str
        Nonempty parameter-to-dataset mapping. The first dataset supplies
        the reference time sequence.
    start_time_hr : float or None
        Inclusive lower time bound in hours, within 1e-8 hours, or None.
    end_time_hr : float or None
        Inclusive upper time bound in hours, within 1e-8 hours, or None.
    every : int
        Positive stride in stored samples after filtering the reference
        sequence by the bounds.

    Returns
    -------
    tuple of float
        Selected times from the reference dataset in ascending order, in
        hours. Every selected dataset must have a stored output within 1e-7
        hours of each selected time.

    Raises
    ------
    ValueError
        If bounds or stride are invalid, the selection is empty, a dataset
        has empty, nonfinite or non-increasing times, or a sample is missing.
    """
    _validate_time_options(start_time_hr, end_time_hr, every)
    if not names:
        message = "Select at least one XMDF temporal dataset"
        raise ValueError(message)
    reference_type = next(iter(names.values()))
    # XMDF.times() can synthesize a regular interval from start/end/dt.
    # The PyTUFLOW adapter reads the actual stored dataset Times array instead.
    actual = np.asarray(reader.stored_times(reference_type), dtype=np.float64)
    if not actual.size or not np.all(np.isfinite(actual)) or np.any(np.diff(actual) <= 0):
        message = f"XMDF {reference_type} has invalid, duplicate or unordered stored output times"
        raise ValueError(message)
    filtered = tuple(
        float(t)
        for t in actual
        if (start_time_hr is None or t >= start_time_hr - 1e-8) and (end_time_hr is None or t <= end_time_hr + 1e-8)
    )[::every]
    if not filtered:
        message = "No XMDF times are within the selected range"
        raise ValueError(message)
    for parameter, data_type in names.items():
        available = np.asarray(reader.stored_times(data_type), dtype=np.float64)
        if not available.size or not np.all(np.isfinite(available)) or np.any(np.diff(available) <= 0):
            message = f"XMDF {parameter} has invalid, duplicate or unordered stored output times"
            raise ValueError(message)
        for time_hr in filtered:
            if not np.any(np.isclose(available, time_hr, atol=1e-7, rtol=0.0)):
                message = f"XMDF {parameter} has no sample at time {time_hr:g} h"
                raise ValueError(message)
    return filtered


def validate_xmdf_surface(
    frame: pd.DataFrame,
    *,
    parameter: str,
    reference: XmdfVertexSurface | None,
) -> XmdfVertexSurface:
    """Validate the coordinates, data and active flags in a PyTUFLOW surface.

    Parameters
    ----------
    frame : pandas.DataFrame
        One row per vertex with x, y, active and value columns. For velocity
        without scalar value, use value-x and value-y components in the same
        units to compute the speed. Coordinates and values retain source units.
    parameter : str
        Parameter key. The velocity key permits the component form.
    reference : XmdfVertexSurface or None
        Reference vertex order and coordinates, if comparison is required.

    Returns
    -------
    XmdfVertexSurface
        One-dimensional float64 x and y arrays, float32 values and boolean
        validity flags. A vertex is valid if it is active and its source
        and float32 values are finite.

    Raises
    ------
    ValueError
        If required columns or active flags are invalid, coordinates are
        empty or nonfinite, lengths differ, or the ordered coordinates do
        not match the reference within 1e-6 in source coordinate units.
    """
    vector_velocity = parameter == "velocity" and "value" not in frame.columns
    required = {"x", "y", "active"} | ({"value-x", "value-y"} if vector_velocity else {"value"})
    if not required.issubset(frame.columns):
        message = f"XMDF {parameter} surface is missing {sorted(required - set(frame.columns))}"
        raise ValueError(message)
    x = np.asarray(pd.to_numeric(frame["x"], errors="coerce"), dtype=np.float64)
    y = np.asarray(pd.to_numeric(frame["y"], errors="coerce"), dtype=np.float64)
    if vector_velocity:
        vx = np.asarray(pd.to_numeric(frame["value-x"], errors="coerce"), dtype=np.float64)
        vy = np.asarray(pd.to_numeric(frame["value-y"], errors="coerce"), dtype=np.float64)
        raw = np.hypot(vx, vy)
    else:
        raw = np.asarray(pd.to_numeric(frame["value"], errors="coerce"), dtype=np.float64)
    active = frame["active"]
    if active.isna().any() or not active.isin([True, False]).all():
        message = f"XMDF {parameter} active flags are not valid booleans"
        raise ValueError(message)
    active_mask = np.asarray(active, dtype=np.bool_)
    if x.ndim != 1 or not x.size or not np.all(np.isfinite(x)) or not np.all(np.isfinite(y)):
        message = f"XMDF {parameter} surface has invalid node coordinates"
        raise ValueError(message)
    if len(y) != len(x) or len(raw) != len(x) or len(active_mask) != len(x):
        message = f"XMDF {parameter} has inconsistent vertex array lengths"
        raise ValueError(message)
    if reference is not None and (
        len(x) != reference.size
        or not np.allclose(x, reference.x, atol=1e-6, rtol=0.0)
        or not np.allclose(y, reference.y, atol=1e-6, rtol=0.0)
    ):
        message = f"XMDF {parameter} node coordinates/order do not match the reference surface"
        raise ValueError(message)
    values = raw.astype(np.float32)
    valid = active_mask & np.isfinite(raw) & np.isfinite(values)
    return XmdfVertexSurface(x=x, y=y, value=values, valid=valid)


def selected_nodes(
    surface: XmdfVertexSurface, mask: NDArray[np.bool_], *, limit: int, smallest: bool = False
) -> NDArray[np.int64]:
    """Select a bounded set of qualifying XMDF vertices.

    Parameters
    ----------
    surface : XmdfVertexSurface
        Source surface with one value per vertex.
    mask : numpy.ndarray of bool
        One-dimensional qualifying mask in vertex order. Include only valid
        values when ranking is required.
    limit : int
        Maximum number of returned vertices, expected to be nonnegative.
    smallest : bool, optional
        When truncating, prefer the smallest values if True, or the largest
        if False. Break equal-value ties by ascending vertex index.

    Returns
    -------
    numpy.ndarray of int64
        Zero-based vertex indices in source order when all qualify within
        the limit, or in priority order when truncation is required.

    Examples
    --------
    >>> import pandas as pd
    >>> from ryan_tuflow.functions.tuflow.xmdf_hotspots import selected_nodes, validate_xmdf_surface
    >>> frame = pd.DataFrame({"x": [0, 1, 2], "y": [0, 0, 0], "active": True, "value": [3, 1, 1]})
    >>> surface = validate_xmdf_surface(frame, parameter="dt", reference=None)
    >>> selected_nodes(surface, surface.valid, limit=2, smallest=True).tolist()
    [1, 2]
    """
    indices = np.flatnonzero(mask).astype(np.int64)
    if len(indices) <= limit:
        return indices
    values = surface.value[indices]
    order = np.lexsort((indices, values if smallest else -values))
    return indices[order[:limit]]


def control_snapshot_records(
    *,
    mesh_name: str,
    time_hr: float,
    parameter: str,
    surface: XmdfVertexSurface,
    limit: float,
    near_fraction: float,
    maximum_points: int,
    optional: Mapping[str, XmdfVertexSurface],
) -> tuple[list[dict[str, object]], int]:
    """Report active near-limit vertices for a single XMDF control snapshot.

    Parameters
    ----------
    mesh_name : str
        Source mesh file label for provenance.
    time_hr : float
        Stored elapsed output time in hours.
    parameter : str
        Dimensionless control parameter key, typically Nu, Nc or Nd.
    surface : XmdfVertexSurface
        Control values and valid mask for the selected time.
    limit : float
        Positive dimensionless control limit.
    near_fraction : float
        Dimensionless fraction of the limit. Comparison with the float32
        product is inclusive.
    maximum_points : int
        Nonnegative maximum count of point records to retain. Truncation
        prefers larger values.
    optional : mapping of str to XmdfVertexSurface
        Additional surfaces in the same vertex order, coordinates and output
        time, whose valid values are reported in their source units.

    Returns
    -------
    list of dict
        Retained point records with vertex index, source coordinates,
        dimensionless value-to-limit ratio and available coincident values.
        An unavailable coincident value is None.
    int
        Total qualifying vertex count before truncation. The count has no
        area weighting or connectivity interpretation.
    """
    near = surface.valid & (surface.value >= near_limit_threshold(limit, near_fraction))
    total = int(np.count_nonzero(near))
    rows: list[dict[str, object]] = []
    for index in selected_nodes(surface, near, limit=maximum_points):
        node = int(index)
        rec: dict[str, object] = {
            "mesh_file": mesh_name,
            "time_hr": time_hr,
            "parameter": parameter,
            "node_index": node,
            "value": float(surface.value[node]),
            "limit": limit,
            "ratio": float(surface.value[node] / limit),
            "near_nodes_total": total,
            "geometry": {"type": "Point", "coordinates": (float(surface.x[node]), float(surface.y[node]))},
        }
        for name, arr in optional.items():
            rec[f"{name}_at_node"] = float(arr.value[node]) if arr.valid[node] else None
        rows.append(rec)
    return rows, total


def dt_snapshot_records(
    *,
    mesh_name: str,
    time_hr: float,
    dt: XmdfVertexSurface,
    controls: Mapping[str, XmdfVertexSurface],
    low_dt: float,
    maximum_points: int,
) -> tuple[list[dict[str, object]], int]:
    """Report active low-timestep vertices for a stored XMDF dt snapshot.

    Parameters
    ----------
    mesh_name : str
        Source mesh file label for provenance.
    time_hr : float
        Stored elapsed output time in hours.
    dt : XmdfVertexSurface
        Values in seconds and valid mask from an actual dt dataset.
    controls : mapping of str to XmdfVertexSurface
        Optional dimensionless control values in the same vertex order and
        coordinates at the same stored time.
    low_dt : float
        Inclusive cutoff in seconds. Only positive valid dt values qualify.
    maximum_points : int
        Nonnegative maximum count of point records to retain. Truncation
        prefers lower dt.

    Returns
    -------
    list of dict
        Retained point records with vertex index, source coordinates, dt in
        seconds and coincident controls. An invalid control value is None.
    int
        Total qualifying vertex count before truncation.
    """
    low = dt.valid & (dt.value > 0) & (dt.value <= low_dt)
    total = int(np.count_nonzero(low))
    rows: list[dict[str, object]] = []
    for index in selected_nodes(dt, low, limit=maximum_points, smallest=True):
        node = int(index)
        rec: dict[str, object] = {
            "mesh_file": mesh_name,
            "time_hr": time_hr,
            "node_index": node,
            "dt_snapshot_s": float(dt.value[node]),
            "low_nodes_total": total,
            "geometry": {"type": "Point", "coordinates": (float(dt.x[node]), float(dt.y[node]))},
        }
        for parameter, surface in controls.items():
            rec[f"{parameter.lower()}_at_node"] = float(surface.value[node]) if surface.valid[node] else None
        rows.append(rec)
    return rows, total
