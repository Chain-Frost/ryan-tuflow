# Ryan TUFLOW

Use Ryan TUFLOW to inspect model inputs, identify runs from result filenames and process
simulation outputs in Python. For batch execution and ready-made reports, use the
[Ryan Tools runner and scripts](https://github.com/Chain-Frost/ryan-tools/tree/main/ryan-scripts/TUFLOW-python).

| Input | Start here |
| --- | --- |
| Result filename | [Identify the event, duration and temporal pattern](#identify-a-run-from-its-filename) |
| TCF and included control files | [Inspect SGS and Quadtree declarations](#inspect-tuflow-model-settings) |
| Tables from multiple simulations | [Result types and processors](docs/PROCESSORS.md) |
| Hourly GeoTIFFs or XMDF data | [Locate small timesteps](#hpc-timestep-hotspot-analysis) |

The base wheel includes tested offline examples in [capabilities.json](src/ryan_tuflow/capabilities.json).
With Ryan Tools installed, use `ryan-tools guide tuflow.result_type` to find the
processor and schema for a result filename, or `ryan-tools guide tuflow.load_result_units`
to read PO time series and check their source unit declarations.

## Install from PyPI

Use Python 3.11 or later. The first example uses the base package.

```console
python -m pip install ryan-tuflow
```

[Optional features](#optional-features) · [Offline installation](#install-offline) ·
[PyPI releases](https://pypi.org/project/ryan-tuflow/) · [Validation](#validation-and-related-projects)

## Identify a run from its filename

This example reads the name alone. You can run it without a model or a results directory.

```python
from pathlib import Path

from ryan_tuflow.classes.tuflow_string_classes import TuflowStringParser

run = TuflowStringParser(Path("M11_01p_00120m_TP01_1d_Q.csv"))
print(run.data_type, run.aep, run.duration, run.tp)
```

The output is `Q 01p 00120m TP01`. These are the tokens in the filename.
Confirm the naming convention against the model before treating them as event metadata.

## Inspect TUFLOW model settings

Run this beside your control file, replacing `model.tcf` with its filename.

```python
from pathlib import Path

from ryan_tuflow.functions.tuflow.model_features import inspect_model_features

features = inspect_model_features(Path("model.tcf"))
print(features.sgs, features.target_distance, features.quadtree)
```

For example, `SGS == ON` and `SGS Sample Target Distance == 1.5` give
`ON` and `1.5 (model distance units; explicit)` for the first two values.

This read-only inspection reports literal SGS and Quadtree settings from a
TCF and its plain `Read File` includes. The target distance is in the model's
distance units. Check the solver TLF for the effective settings, especially
when the advisory reports conditional or unavailable values.

## Optional features

| Extra | Adds |
| --- | --- |
| `dashboard` | Live console reporting |
| `process` | Process and GPU occupancy checks |
| `parquet` | Parquet caches and collection bundles |
| `raster` | Raster and grid analysis |
| `geometry` | PO geometry and coordinate transforms |
| `excel` | Workbook-backed performance review |
| `full` | All package-managed extras |

For example, install all package-managed features with
`python -m pip install "ryan-tuflow[full]"`. Choose an individual extra for a
smaller environment. Ryan Tools installs the `full` profiles.

## Native raster requirements

Workflows that import `osgeo`, including ASC-to-ASC raster operations, require
matching GDAL native libraries and Python bindings. See the Windows bootstrap
and Ubuntu `libgdal-dev` setup in the
[CI workflow](.github/workflows/ryan-tuflow-ci.yml).

The [raster operations](src/ryan_tuflow/functions/tuflow/asc_to_asc_raster_operations.py)
support windowed calculations, per-input masks, NoData policies, and optional
north-up normalization of compatible grids. The
[raster runner](src/ryan_tuflow/functions/tuflow/asc_to_asc_runner.py) accepts
per-process cache, chunk and thread limits and can report timings for each phase.
Ensemble statistics can write original input provenance and source legends.
See the [Ryan Tools operator guide](https://github.com/Chain-Frost/ryan-tools/blob/main/docs/ASC_TO_ASC_NATIVE_OPERATIONS.md)
for scripts and multi-stage workflows.

For optional native ASC-to-ASC parity checks on Windows, set
`ASC_TO_ASC_EXE` to the path of the supported TUFLOW executable and run
`python -m pytest -q tests/functions/tuflow/test_asc_to_asc_executable_parity.py`.
The test looks for a default installation when the variable is unset, and skips
when it cannot find the executable. Use the
[ASC-to-ASC acceptance profile](AGENTS.md#asc_to_asc-acceptance-profile)
to require and record native results.

## Approved PyTUFLOW integration

Model-reading and validation workflows that use PyTUFLOW require the approved
wheel from the pinned Ryan Tools checkout.
[Approved requirement](https://github.com/Chain-Frost/ryan-tools/blob/28ea377ac759845e9d0ec039b5754648ad40224e/repo-scripts/pytuflow-requirement.txt)

Run these commands from that Ryan Tools checkout in the same Python environment
used for this package. Check the installed provider again after resolving other
dependencies.

```console
python repo-scripts/vendor_pytuflow_wheel.py
python -m pip install -r repo-scripts/pytuflow-requirement.txt
python repo-scripts/vendor_pytuflow_wheel.py --installed
```

PyTUFLOW PR 17 merged into upstream `dev`. Qualify an upstream release with the
capability, nested-storm and preflight checks before changing the approved wheel.

## HPC timestep hotspot analysis

Install the `raster` extra to use the [hourly GeoTIFF hotspot algorithms](src/ryan_tuflow/functions/tuflow/hourly_dt_hotspots.py)
and the [XMDF vertex diagnostics](src/ryan_tuflow/functions/tuflow/xmdf_hotspots.py). The XMDF reader also requires the
approved PyTUFLOW wheel. It selects stored per-dataset timestamps and rejects a temporal dataset when the driver maps
it to an extrema group. With the affected decoder, temporal minimum-dt export remains blocked when both temporal and
final groups are present. See [PyTUFLOW #75](https://github.com/Chain-Frost/PyTuflow/issues/75).

## Install offline

Put the selected wheel and its Python dependencies for your platform and
Python version in `wheelhouse`. Provision any native or separately managed
requirements for the features you use.

```console
python -m pip install --no-index --find-links ./wheelhouse "ryan-tuflow"
```

Add an extra inside the package requirement when needed, for example
`ryan-tuflow[full]`.

## Validation and related projects
[Raster and clock evidence](docs/RASTER_AND_CLOCK_EVIDENCE.md) records ensemble, timing and unit checks.

This repository owns TUFLOW result readers, the processor registry and
model-specific raster logic. See [processor development](docs/PROCESSORS.md)
for supported formats and implementation guidance. When comparing results,
retain the source files and confirm the flow, level and time units.
[ryan-spatial](https://github.com/Chain-Frost/ryan-spatial) owns general geospatial
operations. [PMP Toolkit](https://github.com/Chain-Frost/pmp-toolkit/blob/main/docs/MODEL_EXPORTS.md)
documents gross PMP rainfall inputs for TUFLOW and their applicability limits.
[Ryan Tools](https://github.com/Chain-Frost/ryan-tools) owns full workflows, scripts, MCP integration and
legacy import compatibility. See the [compatibility map](https://github.com/Chain-Frost/ryan-tools/blob/main/repo-scripts/migration/compatibility-map.tsv)
for existing imports and their owners.

See [AGENTS.md](AGENTS.md) for installed-wheel validation and the
[CI workflow](.github/workflows/ryan-tuflow-ci.yml) for exact job setup.
See [LICENSE](LICENSE) and [NOTICES.md](NOTICES.md) before redistribution.
