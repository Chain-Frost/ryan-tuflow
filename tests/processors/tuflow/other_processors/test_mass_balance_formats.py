"""Model and node mass-balance CSVs keep distinct scopes and signed metrics."""

from pathlib import Path

import pytest

from ryan_tuflow.processors.tuflow.base_processor import BaseProcessor
from ryan_tuflow.processors.tuflow.other_processors.MBHistoryProcessor import MBHistoryProcessor
from ryan_tuflow.processors.tuflow.other_processors.MBNodeProcessor import MBNodeProcessor


@pytest.mark.parametrize(
    ("suffix", "scope", "header", "record", "expected"),
    [
        (
            "MB",
            "1D and 2D Model",
            '"Time (h)","1D and 2D:","Vol Err","Cum Vol Err","Cum ME (%)"',
            "0.033,,-0.001212357,-0.002,0",
            {"Vol Err": -0.001212357, "Cum Vol Err": -0.002, "Cum ME (%)": 0.0},
        ),
        (
            "MB1D",
            "All 1D Domains",
            '"Time (h)","All 1D Domains:","Q V In","Q V Out"',
            "0.033,,5.079493,-2.5",
            {"Q V In": 5.079493, "Q V Out": -2.5},
        ),
        (
            "MB_HPC",
            "HPC Model",
            '"Time (h)","iStep","dtTarget"',
            "0.033,129,0.5",
            {"iStep": 129.0, "dtTarget": 0.5},
        ),
    ],
)
def test_model_history_preserves_source_metrics_and_selected_scope(
    tmp_path: Path, suffix: str, scope: str, header: str, record: str, expected: dict[str, float]
) -> None:
    source = tmp_path / f"Model_{suffix}.csv"
    source.write_text(f"{header}\n{record}\n", encoding="utf-8")
    processor = BaseProcessor.from_file(source, entity_filter=[scope])
    processor.process()

    assert isinstance(processor, MBHistoryProcessor)
    assert processor.processed
    assert processor.data_type == suffix
    assert processor.dataformat == "ModelMassBalanceHistory"
    assert processor.applied_entity_filter == frozenset({scope})
    assert processor.input_health == "OK"
    assert processor.df["Location"].tolist() == [scope] * len(expected)
    assert processor.df["Time"].tolist() == pytest.approx([0.033] * len(expected))
    assert processor.df.set_index("Type")["Value"].to_dict() == pytest.approx(expected)
    assert "AbsMax" not in processor.df.columns

    absent = BaseProcessor.from_file(source, entity_filter=["Absent Scope"])
    absent.process()
    assert not absent.processed
    assert absent.filtered_empty
    assert absent.df.empty


def test_node_summary_dispatch_and_signed_cumulative_fields(tmp_path: Path) -> None:
    source = tmp_path / "Model_1d_MB.csv"
    source.write_text(
        '"Model","Node:","Up","Down"\n'
        '"Model","Cum %ME",0,0.2\n'
        '"Model","Cum VE",-5.54,6.0\n'
        '"Model","Cum VQ",279054.156,200\n'
        '"Model","Time (h)","Up","Down"\n'
        "1,0.033,9,10\n",
        encoding="utf-8",
    )
    processor = BaseProcessor.from_file(source, entity_filter=["Up"])
    processor.process()

    assert isinstance(processor, MBNodeProcessor)
    assert processor.processed
    assert processor.data_type == "MB_Node"
    assert processor.dataformat == "NodeMassBalanceSummary"
    assert processor.df["Location"].tolist() == ["Up"]
    assert processor.df[["Cum %ME", "Cum VE", "Cum VQ"]].iloc[0].tolist() == pytest.approx([0.0, -5.54, 279054.156])
    assert "Time" not in processor.df.columns


@pytest.mark.parametrize("record", ["0.017,129,0.5,999", "0.017,129"])
def test_model_history_rejects_inconsistent_source_record_width(tmp_path: Path, record: str) -> None:
    source = tmp_path / "Model_MB_HPC.csv"
    source.write_text(f'"Time (h)","iStep","dtTarget"\n{record}\n', encoding="utf-8")
    processor = BaseProcessor.from_file(source)
    processor.process()

    assert not processor.processed
    assert processor.df.empty
