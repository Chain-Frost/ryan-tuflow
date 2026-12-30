# ryan_tuflow/processors/tuflow/max_data_processor.py

"""Read TUFLOW maximums CSV inputs."""

__lazy_modules__ = ["pandas"]

from typing import Any, cast

import pandas as pd
from loguru import logger

from .base_processor import BaseProcessor, ProcessorStatus


class MaxDataProcessor(BaseProcessor):
    """Intermediate base class for processing maximum data types."""

    def read_maximums_csv(self) -> ProcessorStatus:
        """Read configured maximums fields while retaining the source values.

        Returns
        -------
        ProcessorStatus
            SUCCESS after storing data in ``df``, EMPTY_DATAFRAME for a
            parsed table with no rows, HEADER_MISMATCH for a parsed header
            that fails validation, or FAILURE if reading or dtype conversion
            fails.

        Notes
        -----
        Uses the registry's source column names and dtypes. Keeps a shallow
        copy of the nonempty parsed input in ``raw_df`` before header
        validation. Source units, missing values and signs pass through the
        parser. The calling processor reshapes the frame and applies any
        location filter after its identifiers have been normalized.
        """
        usecols: list[str] = list(self.columns_to_use.keys())
        dtype_mapping: dict[str, str] = {column: dtype for column, dtype in self.columns_to_use.items() if dtype}

        read_csv_kwargs: dict[str, Any] = {
            "filepath_or_buffer": self.file_path,
            "header": 0,
            "skipinitialspace": True,
        }
        if usecols:
            read_csv_kwargs["usecols"] = usecols
        if dtype_mapping:
            read_csv_kwargs["dtype"] = dtype_mapping

        try:
            df = cast("pd.DataFrame", pd.read_csv(**read_csv_kwargs))
            logger.debug("CSV file '{}' read successfully with {} rows.", self.file_name, len(df))
        except Exception as exc:
            logger.exception(f"{self.file_name}: Failed to read CSV file '{self.log_path}': {exc}")
            return ProcessorStatus.FAILURE

        if df.empty:
            logger.error(f"{self.file_name}: No data found in file: {self.log_path}")
            return ProcessorStatus.EMPTY_DATAFRAME

        self.raw_df = df.copy(deep=False)

        if not self.check_headers_match(df.columns.tolist()):
            return ProcessorStatus.HEADER_MISMATCH

        if usecols:
            df = df.loc[:, usecols]

        # Callers must apply the entity filter after transforming identifiers:
        # Nmx '.1' / '.2' nodes and Chan 'Channel' are not yet canonical here.
        self.df = df
        return ProcessorStatus.SUCCESS
