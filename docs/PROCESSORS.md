# Develop a TUFLOW result processor

This repository owns the processor implementation, result schemas and runtime
registry. Ryan Tools owns the report and wrapper workflows, the legacy import
shims and MCP integration.

## Choose a base class

- Use [`TimeSeriesProcessor`](../src/ryan_tuflow/processors/tuflow/timeseries_processor.py)
  for a format that fits the shared read, clean and melt pipeline. Implement
  `process_timeseries_raw_dataframe()`, update `self.df` and return the
  appropriate `ProcessorStatus`. Reuse `_normalise_value_dataframe()` for a single
  numeric value column when applicable. See
  [`QProcessor`](../src/ryan_tuflow/processors/tuflow/timeseries_1d/QProcessor.py).
- Use [`MaxDataProcessor`](../src/ryan_tuflow/processors/tuflow/max_data_processor.py)
  for maximums or ccA-style tables. Use its shared reader, reshape the data,
  add common run metadata and apply configured output transformations.
- Use [`BaseProcessor`](../src/ryan_tuflow/processors/tuflow/base_processor.py)
  for specialised layouts that require their own pipeline.

Keep a processor focused on one format. Put reusable TUFLOW parsing and
transformation functions in [`ryan_tuflow.functions`](../src/ryan_tuflow/functions).
Shared domain-independent primitives belong in
[ryan-core](https://github.com/Chain-Frost/ryan-core).

## Register the format

Add an entry to the [packaged runtime registry](../src/ryan_tuflow/classes/tuflow_results_validation_and_datatypes.json).
Use the fields below as applicable.

| Field | Purpose |
| --- | --- |
| `processor` | Concrete processor class name |
| `suffixes` | Each filename suffix identifying the data type |
| `output_columns` | Final column-to-dtype mapping |
| `expected_column_units` | Canonical schema units for homogeneous numeric columns |
| `expected_measurement_units`, `measurement_unit_columns` | Schema units keyed by exact `Type` for mixed measurements such as PO `Value` or POMM `Max` |
| `processingParts.dataformat` | Format selector used by collection combination helpers |
| `processingParts.module` | Optional processor module hint, such as `timeseries_1d` or an absolute `ryan_tuflow` module |
| `processingParts.columns_to_use`, `processingParts.expected_in_header` | Input selection and header validation when required |

Use [`SuffixesConfig`](../src/ryan_tuflow/classes/suffixes_and_dtypes.py) to read
suffixes so filename parsing, discovery and the processor factory share the
registry. Register the concrete class in its subpackage. If the class is part of
the public processor API, follow the lazy export pattern in the
[processor package initializer](../src/ryan_tuflow/processors/tuflow/__init__.py)
and check the [Ryan Tools API guidance](https://github.com/Chain-Frost/ryan-tools/blob/main/repo-scripts/migration/API.md)
for consumer compatibility.

Expected units describe the schema for SI/model-hour workflows. Keep source
evidence separate and preserve the exact `Type` string. For example,
`expected_unit("Q")` returns `"m³/s"` for 1D discharge and
`expected_unit("Value", measurement="V")` returns `"m/s"` for PO.
Unknown labels return `None`. These lookups leave values unchanged.

### Source declarations

The readers support the following optional annotations. Ordinary TUFLOW
files may omit them entirely. These examples describe accepted inputs and
do not imply that all solver versions emit units.

| Input | Example | Recorded evidence |
| --- | --- | --- |
| Model time | `Time (hr)` | `source_column_units["Time"] == "hr"` |
| PO measurement row | `Flow (m3/s)` | `source_measurement_units["Flow"] == "m3/s"` for Type `Flow` |
| 1D channel header | `Q (cms) 001 [Run]` | `source_column_units["Q"] == "cms"` for channel `001` |
| 1D water level | `H (m) C1.1 [Run]` | `source_column_units["US_H"] == "m"` for the upstream end |
| ccA GeoPackage | `Area_Max (m2)` or `Area_Max [m2]` in `gpkg_data_columns.title` | `source_column_units["Area_Max"] == "m2"` |

For 1D Q, V and H, only a known unit immediately after the type prefix
and before the channel ID is an annotation. Other parenthesised text can
be part of an ID. Bracketed CSV run labels, PO location names and map CRS
units provide no hydraulic unit evidence. GeoPackage titles must name
the corresponding attribute on the selected layer. The ccA expectations
follow the SI quantities in the [TUFLOW manual, section 15.2.3](https://docs.tuflow.com/classic-hpc/manual/2026.3/13-Viewing-and-PostProcessing.html).

Each declaration must match its registered quantity and scale. For example,
`m³/s` and `m3/s` agree. A discharge labelled `L/s` or `m/s` fails processing.
Ambiguous annotations that collapse distinct series identifiers fail processing.
Values are never rescaled. Bare headers leave units unknown. When several
input fields supply the same output column or PO type, retain the first
equivalent spelling only if all those fields declare a unit. Validate
declarations even on channels or locations omitted by selection.

Read both maps on the source processor. Collection methods recheck the
participating declarations before combining frames. Parquet stores both
maps once per source and checks them again on replay. The registry and
processing digests invalidate snapshots created under earlier rules.

### Follow source evidence after selection

Combined PO and POMM rows retain `Type`. Use the row's source path to find
its processor and pass `Type` as the `measurement` to `expected_unit()`.
Use `source_column_units.get(column)` for fixed columns and
`source_measurement_units.get(measurement)` for mixed columns. A missing
source declaration is unknown even when the registry has an expected unit.

For compact results, call `compact_basic_info_columns()` before combining
and use its `processor_id` to look up the path. This distinguishes inputs
with the same run code and filename in different directories. Type and
location selection and Parquet replay preserve existing compact IDs.
`build_basic_info_lookup()` returns entries for the current processors in
collection order. Use these entries with the processors' unit maps, or
`attach_basic_info()` to reattach path columns when needed.

## Implement and validate the lifecycle

Validate required headers and columns, reshape to the configured schema and
deliberately handle malformed rows. Add shared filename and run metadata where
the format supports it, apply configured output transformations and run the
processor's validation before setting `self.processed = True`. On failure,
log actionable file and column context, clear `self.df` and leave
`self.processed = False`. This prevents invalid or incomplete results from
entering a collection.

The following example exercises the installed factory and shared pipeline with
an existing 1D discharge result.

```python
from pathlib import Path

from ryan_tuflow.processors.tuflow.base_processor import BaseProcessor

processor = BaseProcessor.from_file(Path("Run_01.0p_0060m_TP01_1d_Q.csv"))
processor.process()
if processor.processed:
    assert processor.expected_unit("Q") == "m³/s"
```

## Verify a processor change

Follow the [installed-wheel validation steps](../AGENTS.md#validate-changes).
Use synthetic files when model results cannot be shared. Cover suffix
recognition and factory selection, valid and malformed input, output schema,
units and changes to cache identity as applicable. Run the focused suites
against the installed wheel.

```console
python -m pytest -q tests/classes/test_suffixes_and_dtypes.py tests/processors/tuflow
```

When a new format affects consumer workflows, verify the report and wrapper
behaviour in [Ryan Tools](https://github.com/Chain-Frost/ryan-tools) and check that
its generic MCP inspection tools can handle the format. Keep processor-specific
implementation guidance here.
