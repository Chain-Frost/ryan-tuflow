# ryan-tuflow

Discovery and processing of TUFLOW results, model inspection, reporting and caches.

## Install from PyPI

Use Python 3.11 or later. The CI runtime matrix covers Python 3.11, 3.13 and 3.15.

```console
python -m pip install ryan-tuflow
```

See [release 26.12.28.1 on PyPI](https://pypi.org/project/ryan-tuflow/26.12.28.1/) for release files and metadata.

```python
from ryan_tuflow.processors.tuflow import POProcessor

assert POProcessor.__name__ == "POProcessor"
```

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

For optional native ASC-to-ASC parity checks on Windows, set
`ASC_TO_ASC_EXE` to the path of the supported TUFLOW executable and run
`python -m pytest -q tests/functions/tuflow/test_asc_to_asc_executable_parity.py`.
The test looks for a default installation when the variable is unset, and skips
when it cannot find the executable.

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

## Install offline

Put the selected wheel and its Python dependencies for your platform and
Python version in `wheelhouse`. Provision any native or separately managed
requirements for the features you use.

```console
python -m pip install --no-index --find-links ./wheelhouse "ryan-tuflow==26.12.28.1"
```

Add an extra inside the package requirement when needed, for example
`ryan-tuflow[full]==26.12.28.1`.

## API and development

This repository owns TUFLOW result readers, the processor registry and model-specific raster logic. See [processor development](docs/PROCESSORS.md) for implementation guidance. The [source API](src/ryan_tuflow/processors/tuflow) uses the `ryan_tuflow` namespace.
[Ryan Tools](https://github.com/Chain-Frost/ryan-tools) owns full workflows, scripts, MCP integration and
legacy import compatibility. See the [compatibility map](https://github.com/Chain-Frost/ryan-tools/blob/main/repo-scripts/migration/compatibility-map.tsv)
for existing imports and their owners.

See [AGENTS.md](AGENTS.md) for installed-wheel validation and the
[CI workflow](.github/workflows/ryan-tuflow-ci.yml) for exact job setup.
See [LICENSE](LICENSE) and [NOTICES.md](NOTICES.md) before redistribution.
