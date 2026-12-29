"""Check optional GeoPackage unit declarations at the ccA collection boundary."""

import sqlite3
from contextlib import closing
from pathlib import Path

import pandas as pd
import pytest

from ryan_tuflow.processors.tuflow.maximums_1d.ccAProcessor import ccAProcessor
from ryan_tuflow.processors.tuflow.processor_collection import ProcessorCollection


def _write_cca_gpkg(path: Path) -> None:
    with closing(sqlite3.connect(path)) as conn:
        conn.executescript(
            """
            CREATE TABLE gpkg_contents (table_name TEXT PRIMARY KEY, data_type TEXT, srs_id INTEGER);
            CREATE TABLE gpkg_geometry_columns (table_name TEXT PRIMARY KEY, column_name TEXT);
            CREATE TABLE cc_1d_ccA_L (fid INTEGER PRIMARY KEY, geom BLOB, Channel TEXT, Area_Max REAL, Dur_10pFul REAL);
            INSERT INTO gpkg_contents VALUES ('cc_1d_ccA_L', 'features', 2227);
            INSERT INTO gpkg_geometry_columns VALUES ('cc_1d_ccA_L', 'geom');
            INSERT INTO cc_1d_ccA_L VALUES (1, NULL, '0001', 0.125, 1.75);
            """
        )


def _write_unit_titles(path: Path, titles: list[tuple[str, str, str]]) -> None:
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute(
            "CREATE TABLE gpkg_data_columns (table_name TEXT NOT NULL, column_name TEXT NOT NULL, name TEXT, "
            "title TEXT, description TEXT, mime_type TEXT, constraint_name TEXT, PRIMARY KEY (table_name, column_name))"
        )
        conn.executemany("INSERT INTO gpkg_data_columns (table_name, column_name, title) VALUES (?, ?, ?)", titles)


@pytest.mark.parametrize(("area_unit", "time_unit"), [("m²", "h"), ("m^2", "hr")])
def test_cca_gpkg_declared_units_preserve_combined_results(tmp_path: Path, area_unit: str, time_unit: str) -> None:
    source = tmp_path / "Run_Results1D.gpkg"
    _write_cca_gpkg(source)
    undeclared = ccAProcessor(file_path=source)
    undeclared.process()
    assert undeclared.processed
    assert undeclared.source_column_units == {}
    assert undeclared.expected_unit("Area_Max") == "m²"
    assert undeclared.expected_unit("Dur_10pFull") == "h"
    collection = ProcessorCollection()
    collection.add_processor(undeclared)
    baseline = collection.combine_1d_maximums()

    _write_unit_titles(
        source,
        [
            ("cc_1d_ccA_L", "Area_Max", f"Area_Max [{area_unit}]"),
            ("cc_1d_ccA_L", "Dur_10pFul", f"Dur_10pFull ({time_unit})"),
            ("cc_1d_ccA_L", "Area_Culv", "Area_Culv (ft²)"),
            ("other_layer", "Area_Max", "Area_Max (ft²)"),
        ],
    )
    declared = ccAProcessor(file_path=source)
    declared.process()
    assert declared.processed
    assert declared.source_column_units == {"Area_Max": area_unit, "Dur_10pFull": time_unit}
    collection = ProcessorCollection()
    collection.add_processor(declared)
    combined = collection.combine_1d_maximums()
    pd.testing.assert_frame_equal(combined, baseline)
    assert combined.loc[0, "Chan ID"] == "0001"
    assert combined.loc[0, "Area_Max"] == 0.125
    assert combined.loc[0, "Dur_10pFull"] == 1.75


@pytest.mark.parametrize("unit", ["m", "ft²", "unrecognised"])
def test_cca_gpkg_invalid_units_cannot_enter_collection(tmp_path: Path, unit: str) -> None:
    source = tmp_path / "Run_Results1D.gpkg"
    _write_cca_gpkg(source)
    _write_unit_titles(
        source, [("cc_1d_ccA_L", "Area_Max", f"Area_Max ({unit})"), ("cc_1d_ccA_L", "Dur_10pFul", "Dur_10pFul (h)")]
    )
    processor = ccAProcessor(file_path=source)
    processor.process()
    assert processor.input_health == "INVALID"
    assert not processor.processed
    assert processor.source_column_units == {}
    collection = ProcessorCollection()
    collection.add_processor(processor)
    assert collection.combine_1d_maximums().empty


def test_cca_gpkg_descriptive_titles_are_undeclared(tmp_path: Path) -> None:
    source = tmp_path / "Run_Results1D.gpkg"
    _write_cca_gpkg(source)
    _write_unit_titles(
        source, [("cc_1d_ccA_L", "Area_Max", "Flow area (maximum)"), ("cc_1d_ccA_L", "Dur_10pFul", "Dur_10pFul")]
    )

    processor = ccAProcessor(file_path=source)
    processor.process()
    assert processor.processed
    assert processor.source_column_units == {}
