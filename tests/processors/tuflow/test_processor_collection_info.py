"""Tests for basic info operations in ProcessorCollection."""

from unittest.mock import MagicMock

import pandas as pd
import pytest

from ryan_tuflow.processors.tuflow.processor_collection import ProcessorCollection


class TestProcessorCollectionInfo:
    def test_build_basic_info_lookup(self):
        pc = ProcessorCollection()

        proc1 = MagicMock()
        proc1.build_basic_info_payload.return_value = {
            "file": "file1.csv",
            "path": "/path/to/file1.csv",
            "other": "ignored",
        }

        proc2 = MagicMock()
        proc2.build_basic_info_payload.return_value = {"file": "file2.csv", "path": "/path/to/file2.csv"}

        pc.processors = [proc1, proc2]

        lookup_df = pc.build_basic_info_lookup(columns=["file", "path"])

        assert not lookup_df.empty
        assert "processor_id" in lookup_df.columns
        assert list(lookup_df["processor_id"]) == [0, 1]
        assert list(lookup_df["file"]) == ["file1.csv", "file2.csv"]
        assert "other" not in lookup_df.columns

    def test_compact_basic_info_columns(self):
        pc = ProcessorCollection()

        proc1 = MagicMock()
        proc1.df = pd.DataFrame({"file": ["file1.csv"], "path": ["/path/1"], "data": [10]})
        proc1.build_basic_info_payload.return_value = {"file": "file1.csv", "path": "/path/1"}

        proc2 = MagicMock()
        proc2.df = pd.DataFrame({"processor_id": [1], "data": [20]})  # Already has id
        proc2.build_basic_info_payload.return_value = {"file": "file2.csv", "path": "/path/2"}

        proc3 = MagicMock()
        proc3.df = pd.DataFrame()
        proc3.build_basic_info_payload.return_value = {"file": "file3.csv", "path": "/path/3"}

        pc.processors = [proc1, proc2, proc3]

        lookup_df = pc.compact_basic_info_columns(columns=["file", "path"])

        assert pc.basic_info_lookup is not None
        assert len(lookup_df) == 3

        # Proc 1 should have id and data, but file and path dropped
        assert "processor_id" in proc1.df.columns
        assert "file" not in proc1.df.columns

        # Proc 2 was untouched
        assert list(proc2.df["data"]) == [20]

        # Proc 3 is empty
        assert proc3.df.empty

    def test_compaction_keeps_surviving_id_and_reserves_known_ids(self):
        collection = ProcessorCollection()
        selected = MagicMock()
        selected.df = pd.DataFrame({"source_id": pd.Series([2], dtype="Int32"), "data": [20]})
        selected.build_basic_info_payload.return_value = {"file": "selected.csv"}
        added = MagicMock()
        added.df = pd.DataFrame({"file": ["added.csv"], "data": [30]})
        added.build_basic_info_payload.return_value = {"file": "added.csv"}
        collection.processors = [selected, added]
        collection.basic_info_lookup = pd.DataFrame(
            {"source_id": pd.Series([0, 1, 2], dtype="Int32"), "file": ["other1.csv", "other2.csv", "selected.csv"]}
        )

        lookup = collection.compact_basic_info_columns(columns=["file"], id_column="source_id")
        assert lookup.set_index("source_id")["file"].to_dict() == {2: "selected.csv", 3: "added.csv"}
        assert selected.df["source_id"].tolist() == [2]
        assert added.df["source_id"].tolist() == [3]
        assert "file" not in added.df

    def test_compaction_rejects_duplicate_existing_source_ids(self):
        collection = ProcessorCollection()
        first = MagicMock()
        first.df = pd.DataFrame({"processor_id": [2], "data": [10]})
        second = MagicMock()
        second.df = pd.DataFrame({"processor_id": [2], "data": [20]})
        collection.processors = [first, second]

        with pytest.raises(ValueError, match="Different processors share a compact source ID"):
            collection.compact_basic_info_columns()

        assert collection.basic_info_lookup is None
        assert first.df.to_dict("list") == {"processor_id": [2], "data": [10]}
        assert second.df.to_dict("list") == {"processor_id": [2], "data": [20]}

    def test_attach_basic_info(self):
        pc = ProcessorCollection()

        lookup_df = pd.DataFrame({"processor_id": [0, 1], "file": ["file1.csv", "file2.csv"]})
        pc.basic_info_lookup = lookup_df

        # Merge success
        df = pd.DataFrame({"processor_id": [0, 1], "data": [10, 20]})
        merged = pc.attach_basic_info(df, drop_id=False)
        assert "file" in merged.columns
        assert list(merged["file"]) == ["file1.csv", "file2.csv"]
        assert "processor_id" in merged.columns

        # Merge and drop
        merged_dropped = pc.attach_basic_info(df, drop_id=True)
        assert "processor_id" not in merged_dropped.columns
        assert "file" in merged_dropped.columns

        # No lookup
        pc.basic_info_lookup = None
        unmerged = pc.attach_basic_info(df)
        assert "file" not in unmerged.columns

        # Empty df
        empty = pc.attach_basic_info(pd.DataFrame())
        assert empty.empty

        # Missing id column
        pc.basic_info_lookup = lookup_df
        df_no_id = pd.DataFrame({"data": [10]})
        unmerged_no_id = pc.attach_basic_info(df_no_id)
        assert "file" not in unmerged_no_id.columns

    def test_discard_raw_dataframes(self):
        pc = ProcessorCollection()
        proc1 = MagicMock()
        proc2 = MagicMock()
        pc.processors = [proc1, proc2]

        count = pc.discard_raw_dataframes()
        assert count == 2
        assert proc1.discard_raw_dataframe.called
        assert proc2.discard_raw_dataframe.called
