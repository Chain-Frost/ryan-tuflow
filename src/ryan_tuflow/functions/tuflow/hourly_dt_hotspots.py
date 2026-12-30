"""Reusable time-aligned TUFLOW HPC dt/Nu/Nc/Nd hotspot algorithms.

Four hourly rasters are compared only at matching output timestamps.
The whole-run dt_Min raster is intentionally not used.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol, cast

import numpy as np
import rasterio
from affine import Affine
from numpy.typing import NDArray
from rasterio.crs import CRS
from scipy import ndimage

PARAMETERS: tuple[str, ...] = ("dt", "Nu", "Nc", "Nd")
CONTROL_PARAMETERS: tuple[str, ...] = ("Nu", "Nc", "Nd")
DEFAULT_CONTROL_LIMITS: dict[str, float] = {"Nu": 1.0, "Nc": 1.0, "Nd": 0.3}


def near_limit_threshold(limit: float, fraction: float) -> np.float32:
    """Compute an inclusive near-limit cutoff in source precision.

    Parameters
    ----------
    limit : float
        Dimensionless control limit.
    fraction : float
        Dimensionless fraction of the control limit.

    Returns
    -------
    numpy.float32
        Product rounded to the precision of the raster or vertex values used
        in the threshold comparison.
    """
    return np.float32(limit * fraction)


HOURLY_PATTERN = re.compile(
    r"^(?P<prefix>.+)_(?P<parameter>dt|Nu|Nc|Nd)_(?P<hour>\d{3})_00_00\.tif$",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class HourlyRasterSet:
    """One time-aligned set of four parameter rasters."""

    hour: int
    paths: Mapping[str, Path]


@dataclass(frozen=True, slots=True)
class GridDefinition:
    """Shared dimensions and georeferencing of validated rasters."""

    shape: tuple[int, int]
    transform: Affine
    crs: CRS
    cell_area_ha: float


def _validate_hour_bounds(min_hour: int | None, max_hour: int | None) -> None:
    if min_hour is not None and min_hour < 0:
        message = "min_hour must be nonnegative"
        raise ValueError(message)
    if max_hour is not None and max_hour < 0:
        message = "max_hour must be nonnegative"
        raise ValueError(message)
    if min_hour is not None and max_hour is not None and min_hour > max_hour:
        message = "min_hour must not exceed max_hour"
        raise ValueError(message)


def _selected_hourly_file(
    path: Path,
    *,
    prefix: str | None,
    min_hour: int | None,
    max_hour: int | None,
) -> tuple[str, int, str] | None:
    """Parse a selected hourly filename, returning prefix, hour and parameter."""
    if not path.is_file():
        return None
    match = HOURLY_PATTERN.fullmatch(path.name)
    if match is None:
        return None
    file_prefix = match.group("prefix")
    if prefix is not None and file_prefix.casefold() != prefix.casefold():
        return None
    hour = int(match.group("hour"))
    if (min_hour is not None and hour < min_hour) or (max_hour is not None and hour > max_hour):
        return None
    parameter = next(name for name in PARAMETERS if name.casefold() == match.group("parameter").casefold())
    return file_prefix, hour, parameter


def discover_hourly_rasters(
    grid_dir: Path,
    *,
    prefix: str | None = None,
    min_hour: int | None = None,
    max_hour: int | None = None,
) -> tuple[str, tuple[HourlyRasterSet, ...]]:
    """Find complete, same-run sets of whole-hour raster outputs.

    Parameters
    ----------
    grid_dir : pathlib.Path
        Directory containing files named ``<prefix>_<parameter>_HHH_00_00.tif``.
    prefix : str or None, optional
        Case-insensitive run prefix. If None, require a unique run in the range.
    min_hour : int or None, optional
        Inclusive lower bound in elapsed hours, or None for no lower bound.
    max_hour : int or None, optional
        Inclusive upper bound in elapsed hours, or None for no upper bound.

    Returns
    -------
    str
        Run prefix using the spelling of the first matching file.
    tuple of HourlyRasterSet
        Discovered hours in ascending order, each with dt, Nu, Nc and Nd paths.

    Raises
    ------
    FileNotFoundError
        If the directory is missing or contains no matching files.
    ValueError
        If bounds are invalid, multiple runs are selected, or an observed hour
        has duplicate rasters or lacks any of the four parameters.

    Notes
    -----
    An hour absent from all four parameters is outside the discovered inventory.
    """
    if not grid_dir.is_dir():
        message = f"Grid directory does not exist: {grid_dir}"
        raise FileNotFoundError(message)
    _validate_hour_bounds(min_hour, max_hour)

    discovered: dict[str, dict[int, dict[str, Path]]] = {}
    actual_prefixes: dict[str, str] = {}
    for path in sorted(grid_dir.iterdir()):
        parsed = _selected_hourly_file(path, prefix=prefix, min_hour=min_hour, max_hour=max_hour)
        if parsed is None:
            continue
        file_prefix, hour, parameter = parsed
        prefix_key = file_prefix.casefold()
        actual_prefixes.setdefault(prefix_key, file_prefix)
        file_set = discovered.setdefault(prefix_key, {}).setdefault(hour, {})
        if parameter in file_set:
            message = f"Duplicate {parameter} raster for hour {hour}: {file_set[parameter]} and {path}"
            raise ValueError(message)
        file_set[parameter] = path

    if not discovered:
        message = f"No matching hourly dt/Nu/Nc/Nd rasters found in {grid_dir}"
        raise FileNotFoundError(message)
    if len(discovered) != 1:
        names = ", ".join(sorted(actual_prefixes.values()))
        message = f"Multiple simulation prefixes found ({names}); select one with the prefix argument"
        raise ValueError(message)
    prefix_key, hourly = next(iter(discovered.items()))
    for hour, paths in sorted(hourly.items()):
        missing = [name for name in PARAMETERS if name not in paths]
        if missing:
            message = f"Incomplete hourly raster set at hour {hour}: missing {', '.join(missing)}"
            raise ValueError(message)
    return actual_prefixes[prefix_key], tuple(HourlyRasterSet(hour=hour, paths=hourly[hour]) for hour in sorted(hourly))


def _require_metre_crs(crs: CRS | None, path: Path) -> CRS:
    if crs is None or not crs.is_projected:
        message = f"Raster requires a projected CRS: {path}"
        raise ValueError(message)
    _, units_to_metres = crs.linear_units_factor
    if not np.isclose(units_to_metres, 1.0, rtol=0.0, atol=1e-9):
        message = f"Raster requires metre-based projected coordinates: {path}"
        raise ValueError(message)
    return crs


def validate_raster_grids(raster_sets: Sequence[HourlyRasterSet]) -> GridDefinition:
    """Require compatible grids before comparing hourly raster values.

    Parameters
    ----------
    raster_sets : sequence of HourlyRasterSet
        Selected hours with dt, Nu, Nc and Nd paths for each hour.

    Returns
    -------
    GridDefinition
        Shared shape (rows, columns), affine transform, CRS and cell area in
        hectares. Area is the absolute affine determinant divided by 10,000.

    Raises
    ------
    ValueError
        If no sets are supplied, a raster is multiband, its CRS is not a
        metre-based projection, its affine determinant is nonfinite or has
        magnitude at most 1e-12, or its grid differs from the first raster.

    Notes
    -----
    Shape and CRS must match. Affine coefficients must agree within the
    precision of 1e-8 used by the affine comparison. No resampling is applied.
    """
    if not raster_sets:
        message = "No hourly raster sets were selected"
        raise ValueError(message)
    reference: GridDefinition | None = None
    for raster_set in raster_sets:
        for parameter in PARAMETERS:
            path = raster_set.paths[parameter]
            with rasterio.open(path) as source:
                if source.count != 1:
                    message = f"Expected a single-band raster: {path}"
                    raise ValueError(message)
                crs = _require_metre_crs(source.crs, path)
                transform = source.transform
                determinant = transform.a * transform.e - transform.b * transform.d
                if not np.isfinite(determinant) or abs(determinant) <= 1e-12:
                    message = f"Raster transform is degenerate: {path}"
                    raise ValueError(message)
                if reference is None:
                    reference = GridDefinition(
                        shape=(source.height, source.width),
                        transform=transform,
                        crs=crs,
                        cell_area_ha=abs(determinant) / 10_000.0,
                    )
                elif (
                    (source.height, source.width) != reference.shape
                    or crs != reference.crs
                    or not transform.almost_equals(reference.transform, precision=1e-8)
                ):
                    message = f"Raster grid/CRS differs from reference raster: {path}"
                    raise ValueError(message)
    if reference is None:
        message = "No raster headers were successfully inspected"
        raise ValueError(message)
    return reference


def read_hour(raster_set: HourlyRasterSet) -> dict[str, tuple[NDArray[np.float32], NDArray[np.bool_]]]:
    """Read values and validity masks for a single output hour.

    Parameters
    ----------
    raster_set : HourlyRasterSet
        Paths to the aligned, single-band dt, Nu, Nc and Nd rasters.

    Returns
    -------
    dict of str to tuple
        Each parameter maps to a float32 value array and a boolean validity
        array, both shaped (rows, columns). Valid pixels have a nonzero band
        mask and a finite value after conversion to float32. Values retain
        source units, expected to be seconds for dt and dimensionless for Nu,
        Nc and Nd.
    """
    result: dict[str, tuple[NDArray[np.float32], NDArray[np.bool_]]] = {}
    for parameter in PARAMETERS:
        with rasterio.open(raster_set.paths[parameter]) as source:
            values = source.read(1).astype(np.float32, copy=False)
            valid = (source.read_masks(1) != 0) & np.isfinite(values)
        result[parameter] = values, valid
    return result


def cell_coordinates(transform: Affine, row: int, col: int) -> tuple[float, float]:
    """Transform raster indices to the centre of a cell.

    Parameters
    ----------
    transform : affine.Affine
        Pixel-to-map transform, including any rotation or shear.
    row : int
        Zero-based row index.
    col : int
        Zero-based column index.

    Returns
    -------
    tuple of float
        Centre coordinates (x, y) in the transform's map units.

    Examples
    --------
    >>> from affine import Affine
    >>> from ryan_tuflow.functions.tuflow.hourly_dt_hotspots import cell_coordinates
    >>> cell_coordinates(Affine(2, 1, 0, 0, -2, 8), 1, 2)
    (6.5, 5.0)
    """
    pixel_x = col + 0.5
    pixel_y = row + 0.5
    return (
        transform.a * pixel_x + transform.b * pixel_y + transform.c,
        transform.d * pixel_x + transform.e * pixel_y + transform.f,
    )


class _ComponentLabeler(Protocol):
    """Narrow SciPy boundary for array return types not exposed by its stubs."""

    def generate_binary_structure(self, rank: int, connectivity: int) -> NDArray[np.bool_]: ...
    def label(self, mask: NDArray[np.bool_], *, structure: NDArray[np.bool_]) -> tuple[NDArray[np.int32], int]: ...
    def find_objects(self, labels: NDArray[np.int32]) -> list[tuple[slice, ...] | None]: ...


def component_cells(
    mask: NDArray[np.bool_], *, connectivity: int, min_cells: int
) -> Iterator[tuple[int, NDArray[np.intp], NDArray[np.intp]]]:
    """Yield contiguous groups of selected raster cells.

    Parameters
    ----------
    mask : numpy.ndarray of bool
        Two-dimensional (rows, columns) mask with True at selected cells.
    connectivity : {4, 8}
        Use shared edges for 4, or shared edges and corners for 8.
    min_cells : int
        Minimum number of cells required to keep a component, at least one.

    Yields
    ------
    tuple of int and numpy.ndarray
        Original one-based component label and matching arrays of zero-based
        full-grid row and column indices. Labels can have gaps after filtering.

    Raises
    ------
    ValueError
        If connectivity is unsupported or min_cells is less than one.
    """
    if connectivity not in (4, 8):
        message = "connectivity must be 4 or 8"
        raise ValueError(message)
    if min_cells < 1:
        message = "min_cells must be at least 1"
        raise ValueError(message)
    labeler = cast("_ComponentLabeler", ndimage)
    structure = labeler.generate_binary_structure(2, 2 if connectivity == 8 else 1)
    labels, _ = labeler.label(mask, structure=structure)
    for component_id, region in enumerate(labeler.find_objects(labels), start=1):
        if region is None:
            continue
        local_rows, local_cols = np.nonzero(labels[region] == component_id)
        if len(local_rows) < min_cells:
            continue
        yield component_id, local_rows + (region[0].start or 0), local_cols + (region[1].start or 0)


def leading_control(values: Mapping[str, float | None], limits: Mapping[str, float]) -> str | None:
    """Identify the largest observed ratio to a control limit.

    Parameters
    ----------
    values : mapping of str to float or None
        Dimensionless control values. None marks an unavailable value.
    limits : mapping of str to float
        Positive dimensionless limit for each available control.

    Returns
    -------
    str or None
        Control name with the largest value-to-limit ratio, or None if all
        values are unavailable. Ties follow the input mapping's iteration
        order. The label is a comparison of coincident values.
    """
    ratios = {name: value / limits[name] for name, value in values.items() if value is not None}
    return max(ratios, key=lambda name: ratios[name]) if ratios else None


def _safe_parameter_values(
    values: NDArray[np.float32],
    valid: NDArray[np.bool_],
    rows: NDArray[np.intp],
    cols: NDArray[np.intp],
) -> NDArray[np.float64]:
    selected = values[rows, cols].astype(np.float64, copy=True)
    selected[~valid[rows, cols]] = np.nan
    return selected


def hourly_dt_records(
    *,
    hour: int,
    arrays: Mapping[str, tuple[NDArray[np.float32], NDArray[np.bool_]]],
    grid: GridDefinition,
    low_dt: float,
    critical_dt: float,
    near_limit_fraction: float,
    limits: Mapping[str, float],
    connectivity: int,
    min_cells: int,
) -> Iterator[dict[str, object]]:
    """Report contiguous low-timestep patches at one output hour.

    Parameters
    ----------
    hour : int
        Elapsed output hour shared by all four rasters.
    arrays : mapping of str to tuple
        Aligned dt, Nu, Nc and Nd value arrays and boolean masks as returned
        by read_hour. Masks must exclude nonfinite values.
    grid : GridDefinition
        Shared raster grid with metre coordinates and cell area in hectares.
    low_dt : float
        Inclusive low-timestep cutoff in seconds. Only positive dt qualifies.
    critical_dt : float
        Inclusive critical cutoff in seconds, typically no larger than low_dt.
    near_limit_fraction : float
        Dimensionless fraction applied to each control limit.
    limits : mapping of str to float
        Positive dimensionless limits for Nu, Nc and Nd.
    connectivity : {4, 8}
        Edge or edge-and-corner adjacency.
    min_cells : int
        Minimum retained patch size in cells, at least one.

    Yields
    ------
    dict of str to object
        One record per retained patch, with hectare area, low and critical
        cell counts, minimum dt in seconds and a point at its cell centre.
        Control values and peaks are None when unavailable. Near-limit flags
        use inclusive cutoffs at float32 precision. The highest control ratio
        at the minimum-dt cell describes co-occurrence.
    """
    dt, dt_valid = arrays["dt"]
    low = dt_valid & (dt > 0) & (dt <= low_dt)
    for component_id, rows, cols in component_cells(low, connectivity=connectivity, min_cells=min_cells):
        component_dt = dt[rows, cols]
        min_index = int(np.argmin(component_dt))
        row, col = int(rows[min_index]), int(cols[min_index])
        at_min: dict[str, float | None] = {}
        peak: dict[str, float | None] = {}
        for parameter in CONTROL_PARAMETERS:
            values, valid = arrays[parameter]
            at_min[parameter] = float(values[row, col]) if valid[row, col] else None
            selected = _safe_parameter_values(values, valid, rows, cols)
            peak[parameter] = float(np.nanmax(selected)) if np.any(np.isfinite(selected)) else None
        record: dict[str, object] = {
            "hour": hour,
            "component": component_id,
            "severity": "critical" if float(component_dt[min_index]) <= critical_dt else "low",
            "min_dt_s": float(component_dt[min_index]),
            "cells_low": len(rows),
            "cells_critical": np.count_nonzero(component_dt <= critical_dt),
            "area_ha": float(len(rows) * grid.cell_area_ha),
            "highest_ratio_at_min": leading_control(at_min, limits),
            "geometry": {"type": "Point", "coordinates": cell_coordinates(grid.transform, row, col)},
        }
        for parameter in CONTROL_PARAMETERS:
            key = parameter.lower()
            record[f"{key}_at_min"] = at_min[parameter]
            record[f"{key}_peak"] = peak[parameter]
            peak_value = peak[parameter]
            is_near = peak_value is not None and (
                np.float32(peak_value) >= near_limit_threshold(limits[parameter], near_limit_fraction)
            )
            record[f"{key}_near"] = int(is_near)
        yield record


def hourly_parameter_records(
    *,
    hour: int,
    arrays: Mapping[str, tuple[NDArray[np.float32], NDArray[np.bool_]]],
    grid: GridDefinition,
    low_dt: float,
    near_limit_fraction: float,
    limits: Mapping[str, float],
    connectivity: int,
    min_cells: int,
) -> Iterator[dict[str, object]]:
    """Report contiguous near-limit control patches at one output hour.

    Parameters
    ----------
    hour : int
        Elapsed output hour shared by all four rasters.
    arrays : mapping of str to tuple
        Aligned dt, Nu, Nc and Nd value arrays and boolean masks as returned
        by read_hour. Masks must exclude nonfinite values.
    grid : GridDefinition
        Shared raster grid with metre coordinates and cell area in hectares.
    low_dt : float
        Inclusive low-timestep cutoff in seconds for counting overlap with
        valid positive dt cells.
    near_limit_fraction : float
        Dimensionless fraction applied to each control limit. The resulting
        float32 threshold is inclusive.
    limits : mapping of str to float
        Positive dimensionless limits for Nu, Nc and Nd.
    connectivity : {4, 8}
        Edge or edge-and-corner adjacency.
    min_cells : int
        Minimum retained patch size in cells, at least one.

    Yields
    ------
    dict of str to object
        One record per retained patch per control. The point marks the
        peak-control cell centre and the record includes its value, ratio and
        any valid coincident dt in seconds, with area in hectares and a count
        of overlapping low-dt cells. Low dt is unnecessary for patch selection.
    """
    dt, dt_valid = arrays["dt"]
    for parameter in CONTROL_PARAMETERS:
        values, valid = arrays[parameter]
        limit = limits[parameter]
        mask = valid & (values >= near_limit_threshold(limit, near_limit_fraction))
        for component_id, rows, cols in component_cells(mask, connectivity=connectivity, min_cells=min_cells):
            subset = values[rows, cols]
            max_index = int(np.argmax(subset))
            row, col = int(rows[max_index]), int(cols[max_index])
            overlapping = dt_valid[rows, cols] & (dt[rows, cols] > 0) & (dt[rows, cols] <= low_dt)
            yield {
                "hour": hour,
                "parameter": parameter,
                "component": component_id,
                "value": float(subset[max_index]),
                "limit": float(limit),
                "ratio": float(subset[max_index] / limit),
                "dt_at_peak_s": float(dt[row, col]) if dt_valid[row, col] else None,
                "cells_near": len(rows),
                "cells_low_dt": np.count_nonzero(overlapping),
                "area_ha": float(len(rows) * grid.cell_area_ha),
                "geometry": {"type": "Point", "coordinates": cell_coordinates(grid.transform, row, col)},
            }


def overall_dt_records(
    *,
    counts: NDArray[np.integer[Any]],
    minimum: NDArray[np.float32],
    hour_of_minimum: NDArray[np.integer[Any]],
    grid: GridDefinition,
    connectivity: int,
    min_cells: int,
) -> Iterator[dict[str, object]]:
    """Group the spatial union of low-timestep cells over the analysed hours.

    Parameters
    ----------
    counts : numpy.ndarray of int
        Grid of counts of selected hours with low dt at each cell. Positive
        counts identify the cells eligible for grouping.
    minimum : numpy.ndarray of float32
        Same-shaped grid of tracked minimum timesteps in seconds. Values
        must be valid where counts are positive.
    hour_of_minimum : numpy.ndarray of int
        Same-shaped grid of elapsed output hours corresponding to minimum.
    grid : GridDefinition
        Shared raster grid with metre coordinates and cell area in hectares.
    connectivity : {4, 8}
        Edge or edge-and-corner adjacency.
    min_cells : int
        Minimum retained patch size in cells, at least one.

    Yields
    ------
    dict of str to object
        One record per retained patch, with union area in hectares, point at
        the minimum-dt cell centre, its stored hour, and recurrence counts.
        The sum of cell-hours adds counts across cells, so several cells can
        contribute to the same output hour.
    """
    for component_id, rows, cols in component_cells(counts > 0, connectivity=connectivity, min_cells=min_cells):
        selected_dt = minimum[rows, cols]
        idx = int(np.argmin(selected_dt))
        row, col = int(rows[idx]), int(cols[idx])
        observed_counts = counts[rows, cols]
        yield {
            "component": component_id,
            "worst_hour": int(hour_of_minimum[row, col]),
            "min_dt_s": float(selected_dt[idx]),
            "cells_ever": len(rows),
            "area_ha": float(len(rows) * grid.cell_area_ha),
            "max_hours_at_cell": int(np.max(observed_counts)),
            "hours_at_worst_cell": int(counts[row, col]),
            "sum_cell_hours": int(np.sum(observed_counts, dtype=np.uint64)),
            "worst_row": row,
            "worst_col": col,
            "geometry": {"type": "Point", "coordinates": cell_coordinates(grid.transform, row, col)},
        }
