"""Exercise optional annotated CSV inputs and unchanged native header forms."""

from pathlib import Path

import pandas as pd
import pytest

from ryan_tuflow.processors.tuflow.base_processor import BaseProcessor
from ryan_tuflow.processors.tuflow.other_processors.POProcessor import POProcessor
from ryan_tuflow.processors.tuflow.processor_collection import ProcessorCollection


def _write_source(path: Path, contents: str) -> BaseProcessor:
    path.write_text(contents, encoding="utf-8")
    processor = BaseProcessor.from_file(path)
    processor.process()
    return processor


@pytest.mark.parametrize("unit", ["m³/s", "m3/s", "cubic metre/second"])
def test_po_annotations_preserve_collection_results(tmp_path: Path, unit: str) -> None:
    source = tmp_path / "Model_01.0p_0060m_TP01_PO.csv"
    samples = "Index,0,5,-99999\nIndex,1,6,18\n"
    unannotated = _write_source(source, "Index,Time,Flow,Water Level\nIndex,Time,Time (s),Gauge\n" + samples)
    annotated = _write_source(
        source, f"Index,Time (hour),Flow ({unit}),Water Level (metre)\nIndex,Time,Time (s),Gauge\n" + samples
    )

    assert unannotated.processed
    assert annotated.processed
    assert unannotated.source_column_units == {}
    assert unannotated.source_measurement_units == {}
    assert annotated.source_column_units == {"Time": "hour"}
    assert annotated.source_measurement_units == {"Flow": unit, "Water Level": "metre"}
    assert annotated.expected_unit("Value", measurement="Flow") == "m³/s"
    assert set(annotated.df["Location"]) == {"Time (s)", "Gauge"}
    pd.testing.assert_frame_equal(annotated.df, unannotated.df)

    expected, actual = ProcessorCollection(), ProcessorCollection()
    expected.add_processor(unannotated)
    expected.add_processor(unannotated)
    actual.add_processor(annotated)
    actual.add_processor(unannotated)
    pd.testing.assert_frame_equal(actual.po_combine(), expected.po_combine())


@pytest.mark.parametrize("retain_raw", [True, False])
def test_po_checks_unselected_annotations_and_partial_coverage(tmp_path: Path, retain_raw: bool) -> None:
    source = tmp_path / "Model_PO.csv"
    contents = "Index,Time,Q (m3/s),{}\nIndex,Time,A,B\nIndex,0,5,8\nIndex,1,6,9\n"
    for second_header in ("Q", "Q (m2/s)"):
        source.write_text(contents.format(second_header), encoding="utf-8")
        processor = BaseProcessor.from_file(source, entity_filter=["A"])
        assert isinstance(processor, POProcessor)
        processor.process(retain_raw=retain_raw)
        if second_header == "Q":
            assert processor.processed
            assert processor.source_measurement_units == {}
            assert set(processor.df["Location"]) == {"A"}
        else:
            assert not processor.processed
            assert processor.input_health == "INVALID"


@pytest.mark.parametrize("unit", ["m³/s", "m3/s", "cms"])
def test_1d_annotations_preserve_collection_results(tmp_path: Path, unit: str) -> None:
    source = tmp_path / "Model_01.0p_0060m_TP01_1d_Q.csv"
    samples = "1,0,5,8\n2,1,6,9\n"
    unannotated = _write_source(source, "Index,Time,Q 001 [m2/s],Q (North) branch [m3/s]\n" + samples)
    annotated = _write_source(
        source, f"Index,Time(hr),Q ({unit}) 001 [m2/s],Q (m3/s) (North) branch [m3/s]\n" + samples
    )

    assert unannotated.processed
    assert annotated.processed
    assert unannotated.source_column_units == {}
    assert annotated.source_column_units == {"Time": "hr", "Q": unit}
    assert annotated.expected_unit("Q") == "m³/s"
    assert set(annotated.df["Chan ID"]) == {"001", "(North) branch"}
    pd.testing.assert_frame_equal(annotated.df, unannotated.df)

    expected, actual = ProcessorCollection(), ProcessorCollection()
    expected.add_processor(unannotated)
    expected.add_processor(unannotated)
    actual.add_processor(annotated)
    actual.add_processor(unannotated)
    pd.testing.assert_frame_equal(actual.combine_1d_timeseries(), expected.combine_1d_timeseries())


def test_1d_h_annotations_track_channel_ends_and_omit_partial_coverage(tmp_path: Path) -> None:
    source = tmp_path / "Model_1d_H.csv"
    samples = "1,0,5,8,10,13\n2,1,6,9,11,14\n"
    unannotated = _write_source(source, "Index,Time,H A.1 [Run],H A.2 [Run],H B.1 [Run],H B.2 [Run]\n" + samples)
    annotated = _write_source(
        source, "Index,Time,H (metre) A.1 [Run],H (m) A.2 [Run],H B.1 [Run],H (metre) B.2 [Run]\n" + samples
    )

    assert unannotated.processed
    assert annotated.processed
    assert unannotated.source_column_units == {}
    assert annotated.source_column_units == {"DS_H": "m"}
    pd.testing.assert_frame_equal(annotated.df, unannotated.df)


@pytest.mark.parametrize(
    ("suffix", "header"),
    [
        ("Q", "Index,Time,Q A [run],Q (m2/s) B [run]"),
        ("Q", "Index,Time,Q (m3/s) A [run],Q (L/s) B [run]"),
        ("V", "Index,Time(s),V A [run],V B [run]"),
        ("H", "Index,Time,H (m) A.1 [run],H (m/s) A.2 [run]"),
    ],
)
def test_1d_rejects_incompatible_annotations(tmp_path: Path, suffix: str, header: str) -> None:
    source = tmp_path / f"Model_1d_{suffix}.csv"
    processor = _write_source(source, header + "\n1,0,5,8\n2,1,6,9\n")
    assert not processor.processed
    assert processor.input_health == "INVALID"
    assert processor.df.empty


@pytest.mark.parametrize(("suffix", "label"), [("SQ", "SQ"), ("1d_L", "LC"), ("1d_TSMB", "MB")])
def test_reporting_histories_keep_model_hours(tmp_path: Path, suffix: str, label: str) -> None:
    source = tmp_path / f"Run_{suffix}.csv"
    processor = _write_source(source, f"Run [Model],Time (h),{label} A [Run]\n1,0,5\n2,1,6\n")
    assert processor.processed
    assert processor.source_column_units == {"Time": "h"}
    assert processor.df["Time"].tolist() == [0.0, 1.0]
    processor.validate_source_units()


@pytest.mark.parametrize(
    ("suffix", "headers"),
    [
        ("1d_Q", "Index,Time,Q (m3/s) Pump [Run],Q Pump [Run]"),
        ("1d_H", "Index,Time,H Pump.1 [Run],H (m) Pump.1 [Run],H Pump.2 [Run]"),
        ("PO", "Index,Time,Q (m3/s),Q\nIndex,Time,Pump,Pump"),
    ],
)
def test_annotations_cannot_merge_distinct_series(tmp_path: Path, suffix: str, headers: str) -> None:
    samples = "1,0,1,2,3\n2,1,4,5,6\n" if suffix == "1d_H" else "1,0,1,2\n2,1,4,5\n"
    processor = _write_source(tmp_path / f"Run_{suffix}.csv", headers + "\n" + samples)
    assert not processor.processed
    assert processor.input_health == "INVALID"
    assert processor.df.empty
