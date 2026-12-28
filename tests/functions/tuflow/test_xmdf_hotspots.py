"""Verify XMDF dataset identity, stored times and active vertex diagnostics."""

from __future__ import annotations

import sys
from pathlib import Path
from types import ModuleType

import numpy as np
import pandas as pd
import pytest

from ryan_tuflow.functions.tuflow.xmdf_hotspots import (
    PyTuflowXmdfReader,
    control_snapshot_records,
    dt_snapshot_records,
    resolve_xmdf_types,
    selected_xmdf_times,
    validate_xmdf_surface,
)


def test_resolve_native_hpc_names_and_reject_ambiguity() -> None:
    names = ["courant no.(hpc)", "wave celerity no.(hpc)", "diffusion no.(hpc)", "minimum dt", "depth", "velocity"]
    assert resolve_xmdf_types(names) == dict(zip(("Nu", "Nc", "Nd", "dt", "depth", "velocity"), names, strict=True))
    with pytest.raises(ValueError, match="Required XMDF dataset"):
        resolve_xmdf_types(["Nc", "Nd"])
    with pytest.raises(ValueError, match="Ambiguous"):
        resolve_xmdf_types(["Nu", "Courant Number", "Nc", "Nd"])
    with pytest.raises(ValueError, match="distinct source datasets"):
        resolve_xmdf_types(names, {"dt": "depth"})


@pytest.mark.parametrize("raw_types", [("Minimum dt/Final",), ("Minimum dt/Final", "Minimum dt")])
def test_final_dt_is_never_read_as_temporal_dt(monkeypatch: pytest.MonkeyPatch, raw_types: tuple[str, ...]) -> None:
    class Driver:
        def data_types(self) -> list[str]:
            return ["Nu", "Nc", "Nd", *raw_types]

        def translate_data_type(self, label: str) -> tuple[str, ...]:
            return ("Minimum dt/Final",) if label == "minimum dt" else (label,)

        def times(self, label: str) -> list[float]:
            assert label != "minimum dt"
            return [0.0, 0.125, 1.0, 2.5]

        def clear_cache(self) -> None:
            pass

    class Reader:
        def __init__(self, _path: Path, *, driver: str) -> None:
            assert driver == "h5py"
            self._driver = Driver()

        def data_types(self) -> list[str]:
            return ["Nu", "Nc", "Nd", "minimum dt"]

        def surface(self, label: str, _time: float) -> pd.DataFrame:
            assert label != "minimum dt"
            return pd.DataFrame({"x": [0.0], "y": [0.0], "value": [0.9], "active": [True]})

    provider = ModuleType("pytuflow")
    monkeypatch.setattr(provider, "XMDF", Reader, raising=False)
    monkeypatch.setitem(sys.modules, "pytuflow", provider)
    reader = PyTuflowXmdfReader(Path("source.xmdf"))
    names = resolve_xmdf_types(reader.data_types())
    controls = {key: names[key] for key in ("Nu", "Nc", "Nd")}
    assert selected_xmdf_times(reader, controls, start_time_hr=None, end_time_hr=None, every=1) == (
        0.0,
        0.125,
        1.0,
        2.5,
    )
    assert ("dt" in names) == (len(raw_types) == 2)
    with pytest.raises(ValueError, match=r"maps temporal XMDF dataset.*Minimum dt/Final"):
        reader.stored_times("minimum dt")
    with pytest.raises(ValueError, match=r"maps temporal XMDF dataset.*Minimum dt/Final"):
        reader.surface("minimum dt", 0.0)


def test_snapshot_records_respect_activity_alignment_and_point_caps() -> None:
    frame = pd.DataFrame(
        {"x": [1.0, 2.0, 3.0], "y": [0.0, 0.0, 0.0], "value": [0.9, 0.95, 1.1], "active": [True, True, False]}
    )
    control = validate_xmdf_surface(frame, parameter="Nu", reference=None)
    dt = validate_xmdf_surface(frame.assign(value=[4.0, 3.0, 1.0]), parameter="dt", reference=control)
    velocity = validate_xmdf_surface(
        frame.drop(columns="value").assign(**{"value-x": [3.0, 5.0, 0.0], "value-y": [4.0, 12.0, 0.0]}),
        parameter="velocity",
        reference=control,
    )
    controls, near_count = control_snapshot_records(
        mesh_name="run.xmdf",
        time_hr=0.125,
        parameter="Nu",
        surface=control,
        limit=1.0,
        near_fraction=0.9,
        maximum_points=1,
        optional={"velocity": velocity, "dt": dt},
    )
    assert near_count == 2
    assert [row["node_index"] for row in controls] == [1]
    assert controls[0]["velocity_at_node"] == pytest.approx(13.0)
    assert controls[0]["dt_at_node"] == pytest.approx(3.0)
    min_dt, low_count = dt_snapshot_records(
        mesh_name="run.xmdf",
        time_hr=0.125,
        dt=dt,
        controls=dict.fromkeys(("Nu", "Nc", "Nd"), control),
        low_dt=4.0,
        maximum_points=1,
    )
    assert low_count == 2
    assert [row["node_index"] for row in min_dt] == [1]
    assert min_dt[0]["nu_at_node"] == pytest.approx(float(np.float32(0.95)))
    with pytest.raises(ValueError, match="node coordinates/order"):
        validate_xmdf_surface(frame.iloc[::-1], parameter="Nc", reference=control)
    with pytest.raises(ValueError, match=r"missing.*active"):
        validate_xmdf_surface(frame.drop(columns="active"), parameter="Nc", reference=control)
