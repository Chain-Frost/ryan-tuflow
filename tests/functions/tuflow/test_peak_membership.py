"""An independent cohort must agree by identity, even at equal row counts."""

import pandas as pd
import pytest

from ryan_tuflow.functions.tuflow.peak_membership import tp_membership, tp_schedule


def test_equal_count_can_hide_substitution_and_membership_is_order_invariant() -> None:
    plan = tp_schedule(["TP01", "TP02", "TP03"])
    rows = pd.DataFrame({"tp_text": ["1", "TP02", "tp 3"]})
    assert tp_membership(rows, tp_schedule(None))["tp_membership_status"] == "UNCHECKED"
    assert tp_membership(rows, plan)["tp_membership_status"] == "MATCHED"

    rows["tp_text"] = ["1", "TP02", "TP04"]
    expected = {
        "count_total": 3,
        "count_distinct_TP": 3,
        "tp_membership_status": "WARNING",
        "tp_membership_warning": "missing TP03; unexpected TP04",
    }
    assert tp_membership(rows, plan) == expected
    assert tp_membership(rows.iloc[::-1], plan) == expected


def test_schedule_rejects_duplicate_canonical_identity() -> None:
    with pytest.raises(ValueError, match="distinct"):
        tp_schedule(["TP01", "1"])
