# ryan-tuflow development

## Package requirements

- Keep the result registry JSON in the wheel. Preserve source fingerprints and update cache invalidation when processing or shared units change.
- Keep basic result discovery and reading available from the base wheel. Provision native GDAL and the approved PyTUFLOW wheel separately for integrations that use them.
- Verify changes to result schemas, cache keys and ordering against the package tests and the Ryan Tools compatibility checks.
- Follow the [processor development guide](docs/PROCESSORS.md) when changing the packaged registry or adding a processor.

## Shared development requirements

- Write Python 3.11-compatible code. Use built-in generics, explicit units and typed public functions.
- Keep imports independent of `ryan_library`. Put shared primitives in `ryan_core`. Ryan Tools owns compatibility shims and full workflows. Check the [API manifest guidance](https://github.com/Chain-Frost/ryan-tools/blob/main/repo-scripts/migration/API.md) and [compatibility map](https://github.com/Chain-Frost/ryan-tools/blob/main/repo-scripts/migration/compatibility-map.tsv) before changing a supported API.
- Keep diagnostics and provenance. Document changes to invalid-input behavior, output schemas or ordering.
- Preserve imported history and use squash merges for subsequent pull requests. Publication requires explicit authorization.

## Validate changes

Use the [CI workflow](.github/workflows/ryan-tuflow-ci.yml) for the exact setup and
dependency pins. From the repository root, run the style and wheel checks.

```console
ruff check src tests ci
ruff format --check src tests ci
python -m build --wheel
python -m twine check --strict dist/*
python ci/policy.py ryan-tuflow --wheel
```

Install the built base wheel in a clean environment and check the installed package.

```console
python -m pip check
python -I ci/smoke.py
```

In a separate clean runtime environment, install the built wheel with `[full]`,
`pytest` and `psutil`. Provision GDAL and the approved PyTUFLOW provider for integration tests. Verify the provider after dependency resolution. Set `ASC_TO_ASC_EXE` for optional native parity as described in the README.

```console
python -m pip check
python -I ci/smoke.py
python -m pytest -q tests
```

Run the installed runtime checks on Windows Python 3.11 and 3.15 and Ubuntu
Python 3.13 as configured in CI. Exercise affected Ryan Tools compatibility
imports in the installed consumer when changing the supported API.

Run strict typing on Python 3.14. Use the CI-pinned Ryan Tools checkout for the shared
[typing constraints](https://github.com/Chain-Frost/ryan-tools/blob/28ea377ac759845e9d0ec039b5754648ad40224e/repo-scripts/ci-typing-constraints.txt)
and [stubs](https://github.com/Chain-Frost/ryan-tools/tree/28ea377ac759845e9d0ec039b5754648ad40224e/typings). Follow the Strict typing job for dependency
installation and copy the shared `typings` directory to the repository root.

```console
pyright --project ci/pyrightconfig.json
```

## ASC_to_ASC acceptance profile

Use a disposable Windows environment with the installed wheel and an approved executable.
Set `ASC_TO_ASC_EXE` to its full path. Run in a fresh PowerShell process from this checkout.

```powershell
$env:RYAN_REQUIRE_ASC = '1'
python -I -m pytest -q -s -rs tests/functions/tuflow/test_asc_to_asc_executable_parity.py --junitxml=asc-parity.xml
```

Require eight passes and no skips. Save the executable hash, wheel version, console output and XML.
Compare clean cells and shared NoData with exact ties for all four statistics, including masks,
geometry and selected source identifiers. Differences need review before any change to tolerances.

## Scientific docstrings

Follow the [shared NumPy documentation standard](https://github.com/Chain-Frost/ryan-tools/blob/main/docs/DEVELOPMENT_GUIDE.md#scientific-documentation-standard).
Document only applicable units, assumptions, evidence, bounds and result interpretation.
Update the API and passing example minimums when expanding the reviewed scope.
Keep deterministic examples small and use regression tests for numerical qualification.
Add import-safe modules to both the scientific-docstrings list in pyproject.toml and the Ruff NumPy
scope in ruff.toml. The pinned specialist runtime action checks public functions and runs those
examples against the installed wheel once on Windows Python 3.11. Keep numpydoc out of runtime extras.
