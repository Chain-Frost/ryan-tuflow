# ryan-tuflow

TUFLOW result processing, file discovery, model inspection and cache support. This is a local migration rehearsal derived from Chain-Frost/ryan-tools at 28ea377a. It has no supported public release.

Import `ryan_tuflow` from Python 3.11 or later. Install the local wheel with its declared dependencies in a clean environment. Run `python -m pytest --import-mode=importlib tests` against the installed package. GDAL features require the corresponding native runtime and Python bindings. Ryan Tools owns the end-user scripts, orchestration and complete installation.

## Included modules

- `ryan_tuflow.classes.suffixes_and_dtypes`
- `ryan_tuflow.classes.tuflow_string_classes`
- `ryan_tuflow.functions.parse_tlf`
- `ryan_tuflow.functions.tlf_ensemble_inventory`
- `ryan_tuflow.functions.tlf_missing_runs`
- `ryan_tuflow.functions.tuflow._cache_policy`
- `ryan_tuflow.functions.tuflow.activity_logs`
- `ryan_tuflow.functions.tuflow.asc_to_asc_raster_operations`
- `ryan_tuflow.functions.tuflow.asc_to_asc_runner`
- `ryan_tuflow.functions.tuflow.codemeter`
- `ryan_tuflow.functions.tuflow.command_plan`
- `ryan_tuflow.functions.tuflow.execution_history`
- `ryan_tuflow.functions.tuflow.gpu_devices`
- `ryan_tuflow.functions.tuflow.gpu_occupancy`
- `ryan_tuflow.functions.tuflow.grid_review`
- `ryan_tuflow.functions.tuflow.hpc_companion`
- `ryan_tuflow.functions.tuflow.loss_combinations`
- `ryan_tuflow.functions.tuflow.model_features`
- `ryan_tuflow.functions.tuflow.peak_membership`
- `ryan_tuflow.functions.tuflow.performance_review`
- `ryan_tuflow.functions.tuflow.po_audit`
- `ryan_tuflow.functions.tuflow.po_measurement_cache`
- `ryan_tuflow.functions.tuflow.po_placement`
- `ryan_tuflow.functions.tuflow.po_section_trials`
- `ryan_tuflow.functions.tuflow.po_timeseries_checks`
- `ryan_tuflow.functions.tuflow.po_vector_reader`
- `ryan_tuflow.functions.tuflow.po_vector_units`
- `ryan_tuflow.functions.tuflow.population_review`
- `ryan_tuflow.functions.tuflow.pytuflow_compatibility`
- `ryan_tuflow.functions.tuflow.raster_publication`
- `ryan_tuflow.functions.tuflow.run_progress`
- `ryan_tuflow.functions.tuflow.runner_settings`
- `ryan_tuflow.functions.tuflow.runner_user_inputs`
- `ryan_tuflow.functions.tuflow.sample_validity`
- `ryan_tuflow.functions.tuflow.soil_loss_validation`
- `ryan_tuflow.functions.tuflow.source_duration_style`
- `ryan_tuflow.functions.tuflow.spatial_grid_review`
- `ryan_tuflow.functions.tuflow.tgc_terrain`
- `ryan_tuflow.functions.tuflow.tuflow_common`
- `ryan_tuflow.functions.tuflow.tuflow_result_naming`
- `ryan_tuflow.functions.tuflow.wrapper_helpers`
- `ryan_tuflow.processors.tuflow._parquet_frames`
- `ryan_tuflow.processors.tuflow.base_processor`
- `ryan_tuflow.processors.tuflow.max_data_processor`
- `ryan_tuflow.processors.tuflow.maximums_1d.CmxProcessor`
- `ryan_tuflow.processors.tuflow.maximums_1d.NmxProcessor`
- `ryan_tuflow.processors.tuflow.maximums_1d.ccAProcessor`
- `ryan_tuflow.processors.tuflow.other_processors.ChanProcessor`
- `ryan_tuflow.processors.tuflow.other_processors.EOFProcessor`
- `ryan_tuflow.processors.tuflow.other_processors.LProcessor`
- `ryan_tuflow.processors.tuflow.other_processors.MBHistoryProcessor`
- `ryan_tuflow.processors.tuflow.other_processors.MBNodeProcessor`
- `ryan_tuflow.processors.tuflow.other_processors.POMMProcessor`
- `ryan_tuflow.processors.tuflow.other_processors.POProcessor`
- `ryan_tuflow.processors.tuflow.other_processors.RLLQProcessor`
- `ryan_tuflow.processors.tuflow.other_processors.RLLQmxProcessor`
- `ryan_tuflow.processors.tuflow.other_processors.RLPHProcessor`
- `ryan_tuflow.processors.tuflow.other_processors.RLPHmxProcessor`
- `ryan_tuflow.processors.tuflow.other_processors.RLRVolProcessor`
- `ryan_tuflow.processors.tuflow.other_processors.RLRVolmxProcessor`
- `ryan_tuflow.processors.tuflow.other_processors.SHmxProcessor`
- `ryan_tuflow.processors.tuflow.other_processors.SQProcessor`
- `ryan_tuflow.processors.tuflow.other_processors.Split2dHProcessor`
- `ryan_tuflow.processors.tuflow.other_processors.Split2dQProcessor`
- `ryan_tuflow.processors.tuflow.other_processors.Split2dVProcessor`
- `ryan_tuflow.processors.tuflow.other_processors.TLFProcessor`
- `ryan_tuflow.processors.tuflow.other_processors.TSMBProcessor`
- `ryan_tuflow.processors.tuflow.parquet_bundle`
- `ryan_tuflow.processors.tuflow.processor_collection`
- `ryan_tuflow.processors.tuflow.reporting_location_helpers`
- `ryan_tuflow.processors.tuflow.reporting_maximums_processor`
- `ryan_tuflow.processors.tuflow.reporting_timeseries_processor`
- `ryan_tuflow.processors.tuflow.source_fingerprint`
- `ryan_tuflow.processors.tuflow.timeseries_1d.CFProcessor`
- `ryan_tuflow.processors.tuflow.timeseries_1d.HProcessor`
- `ryan_tuflow.processors.tuflow.timeseries_1d.QProcessor`
- `ryan_tuflow.processors.tuflow.timeseries_1d.VProcessor`
- `ryan_tuflow.processors.tuflow.timeseries_helpers`
- `ryan_tuflow.processors.tuflow.timeseries_processor`
- `ryan_tuflow.tuflow`
- `ryan_tuflow.tuflow_cache`

## Reproducing the trial

Use the accepted PyTUFLOW build from Ryan Tools at revision 14b4bc08fe016c1f5af28be49954008a56d23e64 for integration tests that exercise the batch validation API. Some tests require the shared Ryan Tools test data at commit b7fca6986abb870564452c6ed8f886461e2e8a10 under tests/test_data. Keep that data outside distributions. Native ASC_to_ASC and Windows-only checks remain separate.
