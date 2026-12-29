"""Read observed material and soil pairs from synthetic raster and GRD check files."""

from pathlib import Path

import fiona
import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin
from shapely.geometry import box, mapping

from ryan_tuflow.functions.tuflow.loss_combinations import (
    ObservedPair,
    UnresolvedLossCombinationError,
    observed_pairs_from_check_grids,
    observed_pairs_from_grd_check,
)


def test_raster_pairs_only_observed(tmp_path: Path) -> None:
    def write(name: str, values: list[list[int]]) -> Path:
        path = tmp_path / name
        with rasterio.open(
            path,
            "w",
            driver="GTiff",
            height=2,
            width=3,
            count=1,
            dtype="int16",
            crs="EPSG:28350",
            transform=from_origin(0, 2, 1, 1),
            nodata=-9999,
        ) as dataset:
            dataset.write(np.asarray(values, dtype="int16"), 1)
        return path

    materials = write("mat.tif", [[1, 1, 2], [2, 2, -9999]])
    soils = write("soil.tif", [[3, 3, 4], [4, 3, 3]])
    active = write("active.tif", [[1, 0, 1], [1, 1, 0]])
    assert observed_pairs_from_check_grids(materials, soils, active_mask_grid=active) == (
        ObservedPair(1, 3, 1),
        ObservedPair(2, 3, 1),
        ObservedPair(2, 4, 2),
    )
    footprint = write("footprint.tif", [[1, 0, 0], [1, 0, -9999]])
    assert observed_pairs_from_check_grids(
        materials, soils, active_mask_grid=active, rainfall_footprint_grid=footprint
    ) == (ObservedPair(1, 3, 1), ObservedPair(2, 4, 1))
    with pytest.raises(UnresolvedLossCombinationError, match="explicit active-cell mask"):
        observed_pairs_from_check_grids(materials, soils, rainfall_footprint_grid=footprint)
    bad = write("bad_footprint.tif", [[-9999, 0, 0], [1, 0, 0]])
    with pytest.raises(UnresolvedLossCombinationError, match="rainfall footprint"):
        observed_pairs_from_check_grids(materials, soils, active_mask_grid=active, rainfall_footprint_grid=bad)


def test_explicitly_active_cell_missing_soil_fails_closed(tmp_path: Path) -> None:
    def raster(name: str, values: list[list[int]]) -> Path:
        path = tmp_path / name
        with rasterio.open(
            path,
            "w",
            driver="GTiff",
            height=1,
            width=2,
            count=1,
            dtype="int16",
            crs="EPSG:28350",
            transform=from_origin(0, 1, 1, 1),
            nodata=-9999,
        ) as dst:
            dst.write(np.asarray(values, dtype="int16"), 1)
        return path

    mat_path = raster("mat.tif", [[1, 1]])
    soil_path = raster("soil.tif", [[2, -9999]])
    active_path = raster("active.tif", [[1, 1]])
    with pytest.raises(UnresolvedLossCombinationError, match="missing material/soil"):
        observed_pairs_from_check_grids(mat_path, soil_path, active_mask_grid=active_path)


def test_native_grd_check_counts_active_colocated_pairs(tmp_path: Path) -> None:
    source = tmp_path / "check.gpkg"
    schema = {"geometry": "Polygon", "properties": {"Code": "int", "Material": "int", "Soil_ID": "int"}}
    with fiona.open(source, "w", driver="GPKG", layer="model_grd_check", crs="EPSG:28350", schema=schema) as dst:
        for i, (code, material, soil_id) in enumerate(((1, 10, 20), (1, 10, 20), (-1, 11, 21), (1, 11, 20))):
            dst.write(
                {
                    "geometry": mapping(box(i, 0, i + 1, 1)),
                    "properties": {"Code": code, "Material": material, "Soil_ID": soil_id},
                }
            )
    assert observed_pairs_from_grd_check(source) == (ObservedPair(10, 20, 2), ObservedPair(11, 20, 1))


def test_native_grd_check_without_soil_field_is_neutral(tmp_path: Path) -> None:
    source = tmp_path / "model_grd_check.gpkg"
    schema = {"geometry": "Polygon", "properties": {"Code": "int", "Material": "int"}}
    with fiona.open(source, "w", driver="GPKG", layer="model_grd_check", crs="EPSG:28350", schema=schema) as dst:
        dst.write({"geometry": mapping(box(0, 0, 1, 1)), "properties": {"Code": 1, "Material": 8}})
    assert observed_pairs_from_grd_check(source) == (ObservedPair(8, -1, 1),)


def test_native_2026_3_single_layer_soil_ids_and_polygon_suffix(tmp_path: Path) -> None:
    source = tmp_path / "Check.gpkg"
    schema = {"geometry": "Polygon", "properties": {"Code": "int", "Material": "int", "Soil_ID_L1": "int"}}
    expected = (
        ObservedPair(1, 2, 12),
        ObservedPair(2, 1, 16),
        ObservedPair(2, 2, 4),
        ObservedPair(3, 1, 16),
        ObservedPair(3, 2, 16),
    )
    layer = "spatial_Overlay_More_grd_check_R"
    with fiona.open(source, "w", driver="GPKG", layer=layer, crs="EPSG:28350", schema=schema) as dst:
        cell = 0
        for pair in expected:
            for _ in range(pair.cell_count):
                x, y = divmod(cell, 8)
                dst.write(
                    {
                        "geometry": mapping(box(x * 10, y * 10, x * 10 + 10, y * 10 + 10)),
                        "properties": {"Code": 1, "Material": pair.material_id, "Soil_ID_L1": pair.soil_id},
                    }
                )
                cell += 1
    with fiona.open(source, "w", driver="GPKG", layer="unrelated_R", crs="EPSG:28350", schema=schema):
        pass
    assert observed_pairs_from_grd_check(source) == expected
    assert observed_pairs_from_grd_check(source, layer=layer) == expected


@pytest.mark.parametrize("extra", ["Soil_ID", "Soil_ID_L2"])
def test_native_grd_check_rejects_competing_or_multilayer_soils(tmp_path: Path, extra: str) -> None:
    source = tmp_path / "Check.gpkg"
    schema = {
        "geometry": "Polygon",
        "properties": {"Code": "int", "Material": "int", "Soil_ID_L1": "int", extra: "int"},
    }
    with fiona.open(source, "w", driver="GPKG", layer="model_grd_check_R", crs="EPSG:28350", schema=schema) as dst:
        dst.write(
            {
                "geometry": mapping(box(0, 0, 1, 1)),
                "properties": {"Code": 1, "Material": 1, "Soil_ID_L1": 2, extra: 3},
            }
        )
    with pytest.raises(UnresolvedLossCombinationError, match="multilayer or competing soil"):
        observed_pairs_from_grd_check(source)
