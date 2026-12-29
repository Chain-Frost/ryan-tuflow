from collections.abc import Callable
from contextlib import chdir
from pathlib import Path

import pandas as pd

from ryan_tuflow.processors.tuflow.other_processors.POMMProcessor import POMMProcessor


def test_pomm_processor_synthetic(tmp_path: Path) -> None:
    """Test POMMProcessor with synthetic data."""
    with chdir(tmp_path):
        csv_path = tmp_path / "Test_Run_POMM.csv"

        raw_data = {
            0: ["Ignore"] * 6,  # Col 0 is dropped
            1: [
                "Location",
                "Time",
                "Maximum (Extracted from Time Series)",
                "Time of Maximum",
                "Minimum (Extracted From Time Series)",
                "Time of Minimum",
            ],  # Col 1 becomes headers
            2: ["Loc1", 10.0, 5.0, 1.0, 1.0, 3.0],  # Data 1
            3: ["Loc2", 20.0, 6.0, 2.0, 2.0, 4.0],  # Data 2
        }
        df_raw = pd.DataFrame(raw_data)
        # Write without header
        df_raw.to_csv(csv_path, index=False, header=False)

        processor = POMMProcessor(file_path=csv_path)
        processor.process()

    assert processor.processed
    assert not processor.df.empty

    # Check columns (Renamed)
    assert "Type" in processor.df.columns  # From Location
    assert "Location" in processor.df.columns  # From Time
    assert "Max" in processor.df.columns
    assert "AbsMax" in processor.df.columns

    # Check values
    loc1 = processor.df[processor.df["Type"] == "Loc1"]
    assert len(loc1) == 1
    assert float(loc1.iloc[0]["Max"]) == 5.0


def test_pomm_processor_robustness(tmp_path: Path) -> None:
    """Test robustness against invalid files."""
    with chdir(tmp_path):
        # Empty file
        empty_path = tmp_path / "Empty_Run_1d_POMM.csv"
        empty_path.touch()
        proc_empty = POMMProcessor(file_path=empty_path)
        proc_empty.process()
        assert not proc_empty.processed

        # Missing columns (after transpose)
        bad_path = tmp_path / "Bad_Run_1d_POMM.csv"
        # Create a file that transposes to missing "Max"
        raw_data = {0: ["HeaderLabel", "Location"], 1: ["Run1", "Loc1"]}
        pd.DataFrame(raw_data).to_csv(bad_path, index=False, header=False)

        proc_bad = POMMProcessor(file_path=bad_path)
        proc_bad.process()
        assert not proc_bad.processed


def test_pomm_processor_real_file(project_test_data: Callable[[str], Path]) -> None:
    """Test POMMProcessor with a retained tutorial result."""
    file_path = project_test_data("tuflow/tutorials/Module_01/results/M01_5m_001_POMM.csv")
    processor = POMMProcessor(file_path=file_path)
    processor.process()

    assert processor.processed
    assert not processor.df.empty
    assert "Max" in processor.df.columns
