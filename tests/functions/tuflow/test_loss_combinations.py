"""Verify loss grouping with structural material and soil inputs."""

from dataclasses import dataclass

import pytest

from ryan_tuflow.functions.tuflow.loss_combinations import (
    AssignmentPairEvidence,
    CellAssignment,
    ObservedPair,
    UnresolvedLossCombinationError,
    effective_loss_signature,
    group_observed_pairs,
    observed_pairs_from_assignments,
)


@dataclass(frozen=True, slots=True)
class Material:
    material_id: int
    initial_loss_mm: float | None
    continuing_loss_mm_h: float | None
    fraction_impervious: float | None
    status: str


@dataclass(frozen=True, slots=True)
class Soil:
    soil_id: int
    method: str
    parameters: tuple[tuple[str, str], ...]
    status: str


def mat(material_id: int, il: float = 0.0, cl: float = 0.0, imp: float = 0.0) -> Material:
    return Material(material_id, il, cl, imp, "defined")


def soil(soil_id: int, il: float = 0.0, cl: float = 0.0) -> Soil:
    return Soil(soil_id, "ILCL", (("IL", str(il)), ("CL", str(cl))), "defined")


def test_only_observed_pairs_and_neutral_collapse() -> None:
    materials = {1: mat(1), 2: mat(2), 3: mat(3, 20.0, 3.0), 4: mat(4, 20.0, 3.0)}
    soils = {1: soil(1), 2: soil(2, 10.0, 1.0), 3: Soil(3, "NONE", (), "defined")}
    groups = group_observed_pairs(
        [
            ObservedPair(1, 2, 8),
            ObservedPair(2, 2, 9),
            ObservedPair(3, 1, 7),
            ObservedPair(4, 3, 11),
            ObservedPair(1, 1, 2),
        ],
        materials,
        soils,
    )
    assert sum(group.cell_count for group in groups) == 37
    assert len(groups) == 3
    assert {group.category for group in groups} == {"no-loss", "soil-only", "material-only"}
    assert next(group for group in groups if group.category == "soil-only").material_ids == (1, 2)
    assert next(group for group in groups if group.category == "material-only").material_ids == (3, 4)


def test_impervious_matters_only_when_soil_active() -> None:
    wet = soil(2, 12.0, 2.0)
    dry = soil(1)
    assert effective_loss_signature(mat(1, imp=0.5), wet)[0] == "coupled"
    assert effective_loss_signature(mat(1, imp=0.5), dry)[0] == "no-loss"
    assert effective_loss_signature(mat(1, imp=0.0), wet)[0] == "soil-only"
    assert effective_loss_signature(mat(1, imp=1.0), wet)[1] != effective_loss_signature(mat(1, imp=0.5), wet)[1]


def test_unsupported_soil_fails_closed() -> None:
    with pytest.raises(UnresolvedLossCombinationError):
        effective_loss_signature(mat(1), Soil(1, "MYSTERY", (), "defined"))
    with pytest.raises(UnresolvedLossCombinationError):
        group_observed_pairs([ObservedPair(1, 99, 1)], {1: mat(1)}, {})
    green_ampt = Soil(1, "GA", (("Suction", "40"), ("Hydraulic Conductivity", "3"), ("Porosity", "0.4")), "defined")
    assert effective_loss_signature(mat(1), green_ampt)[0] == "soil-only"


@pytest.mark.parametrize(
    ("method", "fields"),
    [
        ("GA", (("Suction", "40"),)),
        ("HO", (("IL", "1"), ("IL Rate", "3"))),
        ("CO", (("Hydraulic Conductivity", "3"),)),
        ("SCS", (("Curve Number", "80"),)),
        ("ILCL", (("IL", "nan"), ("CL", "1"))),
        ("GA", (("USDA Soil Type", "CLAY"), ("Porosity", "0.4"))),
    ],
)
def test_missing_or_conflicting_method_parameters_fail_closed(method: str, fields: tuple[tuple[str, str], ...]) -> None:
    with pytest.raises(UnresolvedLossCombinationError):
        effective_loss_signature(mat(1), Soil(1, method, fields, "defined"))


def test_ordered_membership_and_footprint() -> None:
    inventory = observed_pairs_from_assignments(
        [1, 2, 3, 4],
        [
            CellAssignment(1, "root.tgc:1"),
            CellAssignment(2, "nested.tgc:2", (2, 4)),
            CellAssignment(3, "nested.tgc:3", (4,)),
        ],
        [CellAssignment(10, "root.tgc:2"), CellAssignment(20, "soil.tgc:1", (2, 4))],
        rainfall_cells={1, 2, 99},
    )
    assert inventory.observed_pairs == (ObservedPair(1, 10, 1), ObservedPair(2, 20, 1))
    assert inventory.assignment_evidence == (
        AssignmentPairEvidence(1, 10, "root.tgc:1", "root.tgc:2", 1),
        AssignmentPairEvidence(2, 20, "nested.tgc:2", "soil.tgc:1", 1),
    )
    assert (inventory.active_cell_count, inventory.selected_cell_count) == (4, 2)


def test_missing_assignment_outside_rainfall_footprint_stays_unresolved() -> None:
    with pytest.raises(UnresolvedLossCombinationError, match="Missing soil assignment"):
        observed_pairs_from_assignments(
            [1, 2],
            [CellAssignment(1, "root.tgc:1")],
            [CellAssignment(2, "soil.tgc:1", (1,))],
            rainfall_cells={1},
        )


def test_none_cannot_hide_unexpected_parameters() -> None:
    with pytest.raises(UnresolvedLossCombinationError):
        effective_loss_signature(mat(1), Soil(1, "NONE", (("IL", "5"),), "defined"))


def test_zero_ilcl_with_additional_soil_state_is_not_proven_neutral() -> None:
    configured = Soil(1, "ILCL", (("IL", "0"), ("CL", "0"), ("Porosity", "0.4")), "defined")
    assert effective_loss_signature(mat(1, imp=0.5), configured)[0] == "coupled"


def test_parameter_normalization_does_not_round_distinct_values() -> None:
    first = Soil(1, "ILCL", (("IL", "1.00000000000000000000000000001"), ("CL", "1")), "defined")
    second = Soil(2, "ILCL", (("IL", "1.00000000000000000000000000002"), ("CL", "1")), "defined")
    assert effective_loss_signature(mat(1), first) != effective_loss_signature(mat(1), second)
