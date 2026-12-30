"""PO placement vector-quantity and canonical-unit contracts."""

from typing import Literal

VectorQuantity = Literal["velocity", "unit_discharge"]


def validate_vector_threshold(
    declared_quantity: VectorQuantity | None, *, vector_source: str, vector_units: str
) -> VectorQuantity:
    """Validate the quantity and unit of a PO vector threshold.

    Parameters
    ----------
    declared_quantity : VectorQuantity or None
        Quantity associated with the threshold, or None to infer it from
        the selected reader dataset.
    vector_source : str
        Reader dataset label. Supported labels are 'velocity',
        'vector velocity', 'unit flow' and 'vector unit flow'.
    vector_units : str
        Reader unit string. Velocity requires 'm/s' and unit discharge
        requires 'm^2/s'.

    Returns
    -------
    VectorQuantity
        Canonical quantity, either 'velocity' or 'unit_discharge'.

    Raises
    ------
    ValueError
        If the dataset and unit pair is unsupported or the declared
        threshold quantity differs from the reader quantity.

    Notes
    -----
    Uses the reader's dataset labels and canonical units as declared. The
    check does not inspect physical units in the XMDF or rescale values.

    Examples
    --------
    >>> validate_vector_threshold(None, vector_source='unit flow', vector_units='m^2/s')
    'unit_discharge'
    """
    if vector_source in ("vector velocity", "velocity") and vector_units == "m/s":
        actual: VectorQuantity = "velocity"
    elif vector_source in ("vector unit flow", "unit flow") and vector_units == "m^2/s":
        actual = "unit_discharge"
    else:
        msg = f"Unsupported PO vector source/unit pair: {vector_source!r}, {vector_units!r}"
        raise ValueError(msg)
    if declared_quantity is not None and actual != declared_quantity:
        msg = (
            f"min_vector_quantity is {declared_quantity!r}, but the selected "
            f"dataset is {actual!r} ({vector_units}); use a threshold for the selected quantity"
        )
        raise ValueError(msg)
    return actual
