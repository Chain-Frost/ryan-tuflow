"""Reporting-point histories and source-supplied maxima keep separate meanings."""

from pathlib import Path

import pandas as pd
import pytest

from ryan_tuflow.processors.tuflow.base_processor import BaseProcessor
from ryan_tuflow.processors.tuflow.other_processors.RLPHmxProcessor import RLPHmxProcessor
from ryan_tuflow.processors.tuflow.other_processors.RLPHProcessor import RLPHProcessor

MAXIMA_HEADER = '"Model [model.tcf]","ID","Hmax","Time Hmax","dHmax","Time dHmax","Q"\n'


def test_reporting_point_maxima_preserve_source_values_and_associations(tmp_path: Path) -> None:
    history = tmp_path / "Model_RLP_H.csv"
    history.write_text(
        '"Model [model.tcf]","Time (h)","H Up [Model]","H Down [Model]"\n'
        "1,0,-99999,1\n"
        "2,0.5,-2.5,2\n"
        "3,1,0,3\n"
        "4,1.5,42.4816,4\n",
        encoding="utf-8",
    )
    maxima = tmp_path / "Model_RLP_Hmx.csv"
    maxima.write_text(
        MAXIMA_HEADER + '1,"Up",42.4817,1.2814,100038.01562,0.3663,**********\n2,"Down",6,1,7,0.5,-3.0\n',
        encoding="utf-8",
    )
    series = BaseProcessor.from_file(history, entity_filter=["Up"])
    series.process()
    maximum = BaseProcessor.from_file(maxima, entity_filter=["Up"])
    maximum.process()

    assert isinstance(series, RLPHProcessor)
    assert isinstance(maximum, RLPHmxProcessor)
    assert series.processed
    assert maximum.processed
    assert series.data_type == "RLP_H"
    assert maximum.data_type == "RLP_Hmx"
    assert series.raw_df.columns.tolist() == ["Time (h)", "H Up [Model]"]
    assert series.df["Location"].tolist() == ["Up"] * 4
    assert series.df["Time"].tolist() == pytest.approx([0.0, 0.5, 1.0, 1.5])
    assert series.df["Value"].isna().tolist() == [True, False, False, False]
    assert series.df["Value"].dropna().tolist() == pytest.approx([-2.5, 0.0, 42.4816])

    assert maximum.df["Location"].tolist() == ["Up"]
    row = maximum.df.iloc[0]
    assert row["Type"] == "Reporting Point Water Level"
    assert row["Hmax"] == pytest.approx(42.4817)
    assert row["Hmax"] > series.df["Value"].max()
    assert row["Time Hmax"] == pytest.approx(1.2814)
    assert row["dHmax"] == pytest.approx(100038.01562)
    assert row["Time dHmax"] == pytest.approx(0.3663)
    assert pd.isna(row["Q"])
    assert {"Max", "AbsMax"}.isdisjoint(maximum.df.columns)


@pytest.mark.parametrize(
    "records",
    [
        '1,"Up",1,0,0,0,0\n2,"Up",2,0.5,0,0,0\n',
        '1,"Up",1,**********,0,0,0\n',
    ],
    ids=["duplicate-location", "unassociated-peak-time"],
)
def test_reporting_point_maxima_reject_inconsistent_associations(tmp_path: Path, records: str) -> None:
    maxima = tmp_path / "Model_RLP_Hmx.csv"
    maxima.write_text(MAXIMA_HEADER + records, encoding="utf-8")
    processor = BaseProcessor.from_file(maxima)
    processor.process()

    assert not processor.processed
    assert processor.df.empty
