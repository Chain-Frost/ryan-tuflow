# ryan-tuflow development

Keep registry JSON packaged. Preserve source fingerprints and invalidate caches on changes to processing and shared units. Do not require GDAL or PyTUFLOW for basic result reading.

- Support Python 3.11 through 3.15 with Python 3.11-compatible syntax. Use built-in generics, explicit units and typed public functions.
- Keep imports independent of ryan_library. Shared primitives belong to ryan_core. Check the legacy import map in Ryan Tools when changing public names.
- Test the minimum installation and built wheel in a clean environment outside the checkout. Run the focused pytest suite and the relevant Ryan Tools compatibility checks.
- Use the checked-in Ruff configuration and strict Pyright targeting Python 3.11. Test Windows 3.11 and 3.15 first, then Linux portability.
- Keep diagnostics, numerical precision, invalid-input behaviour and source provenance. Document changes to output schemas or ordering.
- Preserve the reviewed history. Use squash-only pull requests after the import. No pushes, releases or publication from this trial.
