"""Qualify the installed PyTuflow XMDF backend using constructed values."""

from __future__ import annotations

from importlib import import_module
from math import hypot
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, cast

import numpy as np
import pytest
from pyproj import CRS

from ryan_tuflow.functions.tuflow.po_vector_reader import PoVectorReaderError, open_po_vector_reader

if TYPE_CHECKING:
    from contextlib import AbstractContextManager

    from numpy.typing import NDArray


class _H5Group(Protocol):
    @property
    def attrs(self) -> dict[str, str]: ...

    def create_group(self, name: str) -> _H5Group: ...

    def create_dataset(self, name: str, *, data: object) -> object: ...


class _H5File(Protocol):
    def __call__(self, path: Path, mode: str) -> AbstractContextManager[_H5Group]: ...


_CRS = CRS.from_epsg(28350)
_FIRST = (300001.0, 6170007.0)
_SECOND = (300009.0, 6170013.0)
_OUTSIDE = (300021.0, 6170022.0)
_NATIVE_SECONDS = (0.0, 200.0, 400.0, 601.0, 801.0, 1001.0)
_ROTATED_MESH = """\
MESH2D 300000 6170000 36.8698976458 1 2 10 10
MESHNAME "PO reader synthetic"
E4Q 1 1 2 5 4 1
E4Q 2 2 3 6 5 1
ND 1 300000 6170000 12
ND 2 300008 6170006 13
ND 3 300016 6170012 14
ND 4 299994 6170008 13
ND 5 300002 6170014 14
ND 6 300010 6170020 15
"""


def _write_group(
    folder: _H5Group,
    name: str,
    values: NDArray[np.float64],
    active: list[tuple[int, ...]],
    *,
    seconds: tuple[float, ...],
    units: str,
) -> None:
    group = folder.create_group(name)
    group.attrs["Grouptype"] = "DATASET VECTOR" if values.ndim == 3 else "DATASET SCALAR"
    group.attrs["TimeUnits"] = "Seconds"
    group.attrs["Units"] = units
    group.create_dataset("Times", data=np.array(seconds, dtype=np.float64))
    group.create_dataset("Values", data=values)
    group.create_dataset("Active", data=np.array(active, dtype=np.uint8))


def _write_inputs(
    tmp_path: Path,
    *,
    unit_flow: bool = True,
    scalar_velocity: bool = False,
    maxima_only: bool = False,
    depth_seconds: tuple[float, ...] = _NATIVE_SECONDS,
    wrong_active_dimensions: bool = False,
) -> tuple[Path, Path]:
    for module in ("h5py", "pytuflow", "pyvista"):
        pytest.importorskip(module)

    mesh = tmp_path / "synthetic.2dm"
    mesh.write_text(_ROTATED_MESH, encoding="ascii")
    xmdf = tmp_path / "synthetic.xmdf"
    components = [(-1.0, 2.0), (2.0, -3.0), (1.0, -2.0), (-2.0, 3.0), (float("nan"), 3.0), (0.0, 0.0)]
    velocity = np.array([[pair] * 6 for pair in components], dtype=np.float64)
    active: list[tuple[int, ...]] = [(1, 1), (1, 1), (1, 1), (1, 1), (1, 1), (1, 1)]
    if unit_flow:
        active[1] = (1, 0)  # vector group marks the second cell inactive
    depth_active: list[tuple[int, ...]] = [(1, 1), (1, 1), (0, 1), (1, 1), (1, 1), (1, 1)]
    if wrong_active_dimensions:
        depth_active = [(1, 1, 1)] * len(_NATIVE_SECONDS)
    depth = np.array([[value] * 6 for value in (1.0, 2.0, 1.5, 2.5, 2.0, 0.0)], dtype=np.float64)

    h5_file = cast(_H5File, import_module("h5py").File)
    with h5_file(xmdf, "w") as file:
        file.create_dataset("File Type", data=np.asarray([b"XMDF"]))
        temporal = file.create_group("Mesh/Temporal")
        _write_group(temporal, "Depth", depth, depth_active, seconds=depth_seconds, units="m")
        if maxima_only:
            maximums = file.create_group("Mesh/Maximums")
            _write_group(maximums, "Velocity", velocity[:1], active[:1], seconds=(0.0,), units="m/s")
        else:
            speed_or_components = (
                np.array([[hypot(*pair)] * 6 for pair in components], dtype=np.float64) if scalar_velocity else velocity
            )
            _write_group(temporal, "Velocity", speed_or_components, active, seconds=_NATIVE_SECONDS, units="m/s")
        if unit_flow:
            _write_group(temporal, "Unit Flow", 2.0 * velocity, active, seconds=_NATIVE_SECONDS, units="m^2/s")
    return xmdf, mesh


def test_signed_unit_flow_selection_projected_axes_and_distinct_native_cells(tmp_path: Path) -> None:
    xmdf, mesh = _write_inputs(tmp_path)
    original = (xmdf.read_bytes(), mesh.read_bytes())
    with open_po_vector_reader(xmdf, mesh, time=0.0, result_crs=_CRS) as reader:
        assert reader.vector_source == "unit flow"
        assert reader.vector_units == "m^2/s"
        assert reader.time_units == "h"
        assert reader.crs == _CRS
        assert reader.cell_count == 2
        assert reader.bounds == (299994.0, 6170000.0, 300016.0, 6170020.0)
        assert reader.support_id(*_FIRST) == reader.support_id(300002.0, 6170007.0) == 0
        assert reader.support_id(*_SECOND) == 1
        assert reader.support_id(*_OUTSIDE) is None
        assert reader.sample(*_FIRST) == pytest.approx((-2.0, 4.0, 1.0))
        assert reader.sample(*_OUTSIDE) is None
    assert (xmdf.read_bytes(), mesh.read_bytes()) == original
    with pytest.raises(PoVectorReaderError, match="closed"):
        reader.sample(*_FIRST)


def test_mismatched_native_wet_flags_and_nonfinite_values_are_missing(tmp_path: Path) -> None:
    xmdf, mesh = _write_inputs(tmp_path)
    with open_po_vector_reader(xmdf, mesh, time=200.0 / 3600, result_crs=_CRS) as reader:
        assert reader.sample(*_FIRST) == pytest.approx((4.0, -6.0, 2.0))
        assert reader.support_id(*_SECOND) == 1
        assert reader.sample(*_SECOND) is None
    with open_po_vector_reader(xmdf, mesh, time=400.0 / 3600, result_crs=_CRS) as reader:
        assert reader.support_id(*_FIRST) == 0
        assert reader.sample(*_FIRST) is None
        assert reader.sample(*_SECOND) == pytest.approx((2.0, -4.0, 1.5))
    with open_po_vector_reader(xmdf, mesh, time=801.0 / 3600, result_crs=_CRS) as reader:
        assert reader.sample(*_FIRST) is None
    with open_po_vector_reader(xmdf, mesh, time=1001.0 / 3600, result_crs=_CRS) as reader:
        assert reader.sample(*_FIRST) == (0.0, 0.0, 0.0)


def test_actual_irregular_time_and_velocity_fallback(tmp_path: Path) -> None:
    xmdf, mesh = _write_inputs(tmp_path, unit_flow=False)
    time = 601.0 / 3600
    with open_po_vector_reader(xmdf, mesh, time=time, result_crs=_CRS) as reader:
        assert reader.time == time
        assert reader.vector_source == "velocity"
        assert reader.vector_units == "m/s"
        assert reader.sample(*_FIRST) == pytest.approx((-2.0, 3.0, 2.5))
    with (
        pytest.raises(PoVectorReaderError, match=r"no exact result.*0\.16694444444444445"),
        open_po_vector_reader(xmdf, mesh, time=600.0 / 3600, result_crs=_CRS),
    ):
        pytest.fail("The regularized time must be rejected.")


def test_depth_time_must_match_independently(tmp_path: Path) -> None:
    different_depth_times = (*_NATIVE_SECONDS[:3], 601.01, *_NATIVE_SECONDS[4:])
    xmdf, mesh = _write_inputs(tmp_path, depth_seconds=different_depth_times)
    with (
        pytest.raises(PoVectorReaderError, match="'depth' has no exact result"),
        open_po_vector_reader(xmdf, mesh, time=601.0 / 3600, result_crs=_CRS),
    ):
        pytest.fail("A different depth timestamp must be rejected.")


@pytest.mark.parametrize("maxima_only", [False, True])
def test_scalar_speed_and_maximum_vectors_are_unsupported(tmp_path: Path, *, maxima_only: bool) -> None:
    xmdf, mesh = _write_inputs(tmp_path, unit_flow=False, scalar_velocity=True, maxima_only=maxima_only)
    with (
        pytest.raises(PoVectorReaderError, match="no temporal signed"),
        open_po_vector_reader(xmdf, mesh, time=0.0, result_crs=_CRS),
    ):
        pytest.fail("A temporal signed vector is required.")


def test_incompatible_2dm_dimensions_are_refused(tmp_path: Path) -> None:
    xmdf, mesh = _write_inputs(tmp_path, wrong_active_dimensions=True)
    with (
        pytest.raises(PoVectorReaderError, match="Could not open the XMDF/2DM snapshot"),
        open_po_vector_reader(xmdf, mesh, time=0.0, result_crs=_CRS),
    ):
        pytest.fail("Active flag dimensions must match the supplied 2DM.")


def test_other_backends_and_non_projected_crs_are_refused(tmp_path: Path) -> None:
    mesh, nc, xmdf = (tmp_path / f"source.{suffix}" for suffix in ("2dm", "nc", "xmdf"))
    for path in (mesh, nc, xmdf):
        path.touch()
    with (
        pytest.raises(PoVectorReaderError, match=r"one \.xmdf result"),
        open_po_vector_reader(nc, mesh, time=0.0, result_crs=_CRS),
    ):
        pytest.fail("An unqualified format must be rejected.")
    with (
        pytest.raises(PoVectorReaderError, match="projected in metres"),
        open_po_vector_reader(xmdf, mesh, time=0.0, result_crs=CRS.from_epsg(4326)),
    ):
        pytest.fail("The sampling frame must be projected in metres.")
