"""Verify reusable same-hour GeoTIFF hotspot calculations."""

from __future__ import annotations

from pathlib import Path
from typing import TypedDict

import numpy as np
import pytest
import rasterio
from affine import Affine
from numpy.typing import NDArray
from rasterio.transform import from_origin

from ryan_tuflow.functions.tuflow.hourly_dt_hotspots import (
    DEFAULT_CONTROL_LIMITS,
    GridDefinition,
    discover_hourly_rasters,
    hourly_dt_records,
    hourly_parameter_records,
    overall_dt_records,
    read_hour,
    validate_raster_grids,
)


class _RecordInputs(TypedDict):
    hour: int
    arrays: dict[str, tuple[NDArray[np.float32], NDArray[np.bool_]]]
    grid: GridDefinition
    low_dt: float
    near_limit_fraction: float
    limits: dict[str, float]
    min_cells: int


def _write_grid(path: Path, values: NDArray[np.float32], transform: Affine, crs: str = "EPSG:7851") -> None:
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        height=values.shape[0],
        width=values.shape[1],
        count=1,
        dtype="float32",
        crs=crs,
        transform=transform,
        nodata=-9999,
    ) as output:
        output.write(values, 1)


def test_discovery_selects_matching_quartets(tmp_path: Path) -> None:
    for name in ("dt", "Nu", "Nc", "Nd"):
        (tmp_path / f"Run_{name}_018_00_00.tif").touch()
    (tmp_path / "Run_dt_Min.tif").touch()
    (tmp_path / "Run_dt_019_00_00.tif").touch()
    (tmp_path / "Other_Nc_018_00_00.tif").touch()

    prefix, sets = discover_hourly_rasters(tmp_path, prefix="run", min_hour=18, max_hour=18)
    assert prefix == "Run"
    assert [item.hour for item in sets] == [18]
    assert set(sets[0].paths) == {"dt", "Nu", "Nc", "Nd"}
    with pytest.raises(ValueError, match="Multiple simulation prefixes"):
        discover_hourly_rasters(tmp_path)
    with pytest.raises(ValueError, match="Incomplete hourly raster set at hour 19"):
        discover_hourly_rasters(tmp_path, prefix="Run")


def test_raster_records_respect_alignment_nodata_and_float32_threshold(tmp_path: Path) -> None:
    transform = from_origin(100, 200, 10, 10)
    values = {
        "dt": [[2, -9999], [-9999, 4]],
        "Nu": [[0.9, -9999], [-9999, 0.8]],
        "Nc": [[0.2, 0.3], [0.4, 0.5]],
        "Nd": [[0.1, 0.2], [0.2, 0.2]],
    }
    for name, grid in values.items():
        _write_grid(tmp_path / f"Run_{name}_018_00_00.tif", np.array(grid, dtype=np.float32), transform)
    _, sets = discover_hourly_rasters(tmp_path)
    grid = validate_raster_grids(sets)
    arrays = read_hour(sets[0])
    assert arrays["dt"][1].tolist() == [[True, False], [False, True]]
    common: _RecordInputs = {
        "hour": 18,
        "arrays": arrays,
        "grid": grid,
        "low_dt": 5.0,
        "near_limit_fraction": 0.9,
        "limits": DEFAULT_CONTROL_LIMITS,
        "min_cells": 1,
    }
    records = list(hourly_dt_records(**common, critical_dt=3.0, connectivity=8))
    assert len(records) == 1
    assert records[0]["geometry"] == {"type": "Point", "coordinates": (105.0, 195.0)}
    assert records[0]["cells_low"] == 2
    assert records[0]["area_ha"] == pytest.approx(0.02)
    assert records[0]["nu_near"] == 1
    assert records[0]["highest_ratio_at_min"] == "Nu"
    assert len(list(hourly_dt_records(**common, critical_dt=3.0, connectivity=4))) == 2
    parameters = list(hourly_parameter_records(**common, connectivity=8))
    assert [record["parameter"] for record in parameters] == ["Nu"]
    assert parameters[0]["dt_at_peak_s"] == 2.0
    assert parameters[0]["cells_low_dt"] == 1

    overall = list(
        overall_dt_records(
            counts=np.array([[2, 0], [0, 3]]),
            minimum=np.array([[2, np.inf], [np.inf, 4]], dtype=np.float32),
            hour_of_minimum=np.array([[18, -1], [-1, 19]]),
            grid=grid,
            connectivity=8,
            min_cells=1,
        )
    )
    assert overall[0]["worst_hour"] == 18
    assert overall[0]["max_hours_at_cell"] == 3
    assert overall[0]["hours_at_worst_cell"] == 2
    assert overall[0]["sum_cell_hours"] == 5

    path = sets[0].paths["Nd"]
    nd = np.array(values["Nd"], dtype=np.float32)
    _write_grid(path, nd, from_origin(101, 200, 10, 10))
    with pytest.raises(ValueError, match="differs from reference"):
        validate_raster_grids(sets)
    _write_grid(path, nd, transform, crs="EPSG:4326")
    with pytest.raises(ValueError, match="requires a projected CRS"):
        validate_raster_grids(sets)
