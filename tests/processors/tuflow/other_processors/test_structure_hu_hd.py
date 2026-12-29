"""Combined PO and POMM preserve upstream and downstream structure water levels."""

from pathlib import Path

import pytest

from ryan_tuflow.processors.tuflow.base_processor import BaseProcessor
from ryan_tuflow.processors.tuflow.processor_collection import ProcessorCollection

UPSTREAM = "U/S Structure Water Level"
DOWNSTREAM = "D/S Structure Water Level"


def test_combined_po_keeps_both_structure_measurements_at_selected_location(tmp_path: Path) -> None:
    source = tmp_path / "Model_PO.csv"
    source.write_text(
        f"Model,Time,{UPSTREAM},{DOWNSTREAM},{UPSTREAM}\n"
        "Model,Time,Bridge,Bridge,Other\n"
        "1,0,-99999,-99999,43\n"
        "2,0.5,38.6572,38.3981,44\n"
        "3,1.0,40.7877,40.6995,45\n",
        encoding="utf-8",
    )
    processor = BaseProcessor.from_file(source, entity_filter=["Bridge"])
    processor.process()
    assert processor.processed

    collection = ProcessorCollection()
    collection.add_processor(processor)
    collection.filter_locations(["Bridge"])
    frame = collection.po_combine()
    assert frame["Location"].tolist() == ["Bridge"] * 6
    assert set(frame["Type"].tolist()) == {UPSTREAM, DOWNSTREAM}
    for measurement, wet_values in ((UPSTREAM, [38.6572, 40.7877]), (DOWNSTREAM, [38.3981, 40.6995])):
        rows = frame.loc[frame["Type"].eq(measurement)].sort_values("Time")
        assert rows["Time"].tolist() == pytest.approx([0.0, 0.5, 1.0])
        assert rows["Value"].tolist() == pytest.approx([-99999.0, *wet_values])
        assert rows["AbsValue"].isna().tolist() == [True, False, False]
        assert rows["AbsValue"].dropna().tolist() == pytest.approx(wet_values)


def test_pomm_retains_structure_minimum_and_excludes_dry_marker_from_derived_peaks(tmp_path: Path) -> None:
    source = tmp_path / "Model_POMM.csv"
    source.write_text(
        f"Model,Location,{UPSTREAM},{DOWNSTREAM},{UPSTREAM}\n"
        "Model,Time,Bridge,Bridge,Other\n"
        "Model,Maximum (Extracted from Time Series),40.7877,40.6995,45\n"
        "Model,Time of Maximum,1.0,0.75,1.0\n"
        "Model,Minimum (Extracted From Time Series),-99999,-99999,43\n"
        "Model,Time of Minimum,0.0,0.0,0.0\n",
        encoding="utf-8",
    )
    processor = BaseProcessor.from_file(source, entity_filter=["Bridge"])
    processor.process()
    assert processor.processed
    assert processor.df["Location"].tolist() == ["Bridge", "Bridge"]
    assert set(processor.df["Type"].tolist()) == {UPSTREAM, DOWNSTREAM}
    for measurement, maximum, time_of_maximum in ((UPSTREAM, 40.7877, 1.0), (DOWNSTREAM, 40.6995, 0.75)):
        rows = processor.df.loc[processor.df["Type"].eq(measurement)]
        assert len(rows) == 1
        peak = rows.iloc[0]
        assert peak["Min"] == -99999
        assert peak["Max"] == pytest.approx(maximum)
        assert peak["Tmax"] == pytest.approx(time_of_maximum)
        assert peak["AbsMax"] == pytest.approx(maximum)
        assert peak["SignedAbsMax"] == pytest.approx(maximum)
