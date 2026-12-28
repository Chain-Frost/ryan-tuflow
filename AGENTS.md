# ryan-tuflow development

## Package requirements

- Keep the result registry JSON in the wheel. Preserve source fingerprints and update cache invalidation when processing or shared units change.
- Keep basic result discovery and reading available from the base wheel. Provision native GDAL and the approved PyTUFLOW wheel separately for integrations that use them.
- Verify changes to result schemas, cache keys and ordering against the package tests and the Ryan Tools compatibility checks.

## Shared development requirements

- Write Python 3.11-compatible code. Use built-in generics, explicit units and typed public functions.
- Keep imports independent of `ryan_library`. Put shared primitives in `ryan_core` and check the Ryan Tools legacy import map when changing an API.
- Keep diagnostics and provenance. Document changes to invalid-input behavior, output schemas or ordering.
- Validate the built wheel in clean environments. Run `python -m pip check`, `python -I ci/smoke.py` and the relevant installed-wheel and consumer compatibility tests.
- Use the checked-in Ruff configuration and run `pyright --project ci/pyrightconfig.json` with the CI typing dependencies. Validate runtime behavior on Windows Python 3.11 and 3.15 and on Linux as configured in CI.
- Preserve imported history and use squash merges for subsequent pull requests. Publication requires explicit authorization.
