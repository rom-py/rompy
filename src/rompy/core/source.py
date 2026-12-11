"""Rompy source objects."""

from abc import ABC, abstractmethod
from functools import cached_property
from pathlib import Path
from typing import Literal, Optional, Union
import json
import hashlib

import fsspec
import intake
import pandas as pd
import wavespectra
import xarray as xr
from intake.catalog import Catalog
from intake.catalog.local import YAMLFileCatalog
from oceanum.datamesh import Connector
from pydantic import ConfigDict, Field, model_validator, PrivateAttr

from rompy.core.filters import Filter
from rompy.logging import get_logger
from rompy.core.types import DatasetCoords, RompyBaseModel

logger = get_logger(__name__)


def render_datetimes(dict_obj: dict) -> dict:
    """Convert datetime objects in a dictionary to ISO format strings.

    Parameters
    ----------
    dict_obj : dict
        The dictionary to process.

    Returns
    -------
    dict
        The processed dictionary with datetime objects converted to strings.
    """
    for key, value in dict_obj.items():
        if isinstance(value, dict):
            dict_obj[key] = render_datetimes(value)
        if isinstance(value, list):
            for i, item in enumerate(value):
                if isinstance(item, dict):
                    value[i] = render_datetimes(item)
                elif hasattr(item, "isoformat"):
                    value[i] = item.isoformat()
        elif hasattr(value, "isoformat"):
            dict_obj[key] = value.isoformat()
    return dict_obj


def dict_to_key(data: dict) -> str:
    """Convert a dictionary to a hashable key string.

    This function converts a dictionary uniquely to a string
    which can be used as a hashable key.

    Parameters
    ----------
    data : dict
        The dictionary to convert.

    Returns
    -------
    str
        A string representation of the sorted dictionary items.
    """
    data = render_datetimes(data)
    unique_str = json.dumps(data, sort_keys=True)
    hash_str = hashlib.sha256(unique_str.encode()).hexdigest()
    return hash_str


# Import stubs for classes moved to rompy_binary_datasources
try:
    from rompy_binary_datasources import SourceDataset, SourceTimeseriesDataFrame
except ImportError:
    from rompy.utils import create_import_error_class

    # Create stub classes that will raise a helpful error when instantiated
    SourceDataset = create_import_error_class("SourceDataset")
    SourceTimeseriesDataFrame = create_import_error_class("SourceTimeseriesDataFrame")


class SourceBase(RompyBaseModel, ABC):
    """Abstract base class for a source dataset."""

    model_type: Literal["base_source"] = Field(
        description="Model type discriminator, must be overriden by a subclass",
    )

    @abstractmethod
    def _open(self) -> xr.Dataset:
        """This abstract private method should return a xarray dataset object."""
        pass

    @cached_property
    def coordinates(self) -> xr.Dataset:
        """Return the coordinates of the datasource."""
        return self.open().coords

    def open(self, variables: list = [], filters: Filter = {}, **kwargs) -> xr.Dataset:
        """Return the filtered dataset object.

        Parameters
        ----------
        variables : list, optional
            List of variables to select from the dataset.
        filters : Filter, optional
            Filters to apply to the dataset.

        Notes
        -----
        The kwargs are only a placeholder in case a subclass needs to pass additional
        arguments to the open method.

        """
        ds = self._open()
        if variables:
            try:
                ds = ds[variables]
            except KeyError as e:
                dataset_variables = list(ds.data_vars.keys())
                missing_variables = list(set(variables) - set(dataset_variables))
                raise ValueError(
                    f"Cannot find requested variables in dataset.\n\n"
                    f"Requested variables in the Data object: {variables}\n"
                    f"Available variables in source dataset: {dataset_variables}\n"
                    f"Missing variables: {missing_variables}\n\n"
                    f"Please check:\n"
                    f"1. The variable names in your Data object, make sure you check for default values\n"
                    f"2. The data source contains the expected variables\n"
                    f"3. If using a custom data source, ensure it creates variables with the correct names"
                ) from e
        if filters:
            ds = filters(ds)
        return ds


class SourceFile(SourceBase):
    """Source dataset from file to open with xarray.open_dataset."""

    model_type: Literal["file"] = Field(
        default="file",
        description="Model type discriminator",
    )
    uri: Union[str, Path] = Field(description="Path to the dataset")
    kwargs: dict = Field(
        default={},
        description="Keyword arguments to pass to xarray.open_dataset",
    )

    variable: Optional[str] = Field(
        default=None,
        description="Variable to select from the dataset",
    )

    # Enable arbitrary types for Path objects
    model_config = ConfigDict(arbitrary_types_allowed=True)

    def __str__(self) -> str:
        return f"SourceFile(uri={self.uri})"

    def _open(self) -> Union[xr.Dataset, xr.DataArray]:
        # Handle Path objects by using str() to ensure compatibility
        uri_str = str(self.uri) if isinstance(self.uri, Path) else self.uri
        if self.variable:
            # If a variable is specified, open the dataset and select the variable
            return xr.open_dataset(uri_str, **self.kwargs)[self.variable]
        else:
            return xr.open_dataset(uri_str, **self.kwargs)


class SourceIntake(SourceBase):
    """Source dataset from intake catalog.

    note
    ----
    The intake catalog can be prescribed either by the URI of an existing catalog file
    or by a YAML string defining the catalog. The YAML string can be obtained from
    calling the `yaml()` method on an intake dataset instance.

    """

    model_type: Literal["intake"] = Field(
        default="intake",
        description="Model type discriminator",
    )
    dataset_id: str = Field(description="The id of the dataset to read in the catalog")
    catalog_uri: Optional[str | Path] = Field(
        default=None,
        description="The URI of the catalog to read from",
    )
    catalog_yaml: Optional[str] = Field(
        default=None,
        description="The YAML string of the catalog to read from",
    )
    kwargs: dict = Field(
        default={},
        description="Keyword arguments to define intake dataset parameters",
    )

    @model_validator(mode="after")
    def check_catalog(self) -> "SourceIntake":
        if self.catalog_uri is None and self.catalog_yaml is None:
            raise ValueError("Either catalog_uri or catalog_yaml must be provided")
        elif self.catalog_uri is not None and self.catalog_yaml is not None:
            raise ValueError("Only one of catalog_uri or catalog_yaml can be provided")
        return self

    def __str__(self) -> str:
        return f"SourceIntake(catalog_uri={self.catalog_uri}, dataset_id={self.dataset_id})"

    @property
    def catalog(self) -> Catalog:
        """The intake catalog instance."""
        if self.catalog_uri:
            return intake.open_catalog(self.catalog_uri)
        else:
            fs = fsspec.filesystem("memory")
            fs_map = fs.get_mapper()
            fs_map["/temp.yaml"] = self.catalog_yaml.encode("utf-8")
            return YAMLFileCatalog("temp.yaml", fs=fs)

    def _open(self) -> xr.Dataset:
        return self.catalog[self.dataset_id](**self.kwargs).to_dask()


# Length of a catalogue time stamp -> its format and the period it covers
_CATALOG_TIME_FORMATS = {
    4: ("%Y", pd.DateOffset(years=1)),
    6: ("%Y%m", pd.DateOffset(months=1)),
    8: ("%Y%m%d", pd.DateOffset(days=1)),
    10: ("%Y%m%d%H", pd.DateOffset(hours=1)),
    12: ("%Y%m%d%H%M", pd.DateOffset(minutes=1)),
}


def _catalog_period_bounds(stamps: pd.Series, end: bool) -> pd.Series:
    """Start (or exclusive end) of the periods named by catalogue time stamps."""
    # A stamp column with a blank is read as float64 by pandas: 201710 -> "201710.0"
    stamps = stamps.astype("string").str.strip().str.replace(r"\.0*$", "", regex=True)
    bounds = pd.Series(pd.NaT, index=stamps.index, dtype="datetime64[ns]")
    for length, (fmt, period) in _CATALOG_TIME_FORMATS.items():
        rows = stamps.str.len() == length
        if rows.any():
            times = pd.to_datetime(stamps[rows], format=fmt, errors="coerce")
            bounds[rows] = times + period if end else times
    return bounds


def catalog_rows_in_window(
    df: pd.DataFrame, columns: tuple[str, str], start, stop
) -> pd.Series:
    """Rows of an intake-esm catalogue whose files overlap a time window.

    Parameters
    ----------
    df : pandas.DataFrame
        The catalogue table.
    columns : tuple of str
        The columns with the first and last period of each file, as compact time
        stamps (``YYYY``, ``YYYYMM``, ``YYYYMMDD``, ``YYYYMMDDHH`` or
        ``YYYYMMDDHHMM``). A file covers the whole of its last period: ``201710``
        ends at 2017-11-01 00:00.
    start, stop : datetime-like
        The window, inclusive.

    Returns
    -------
    pandas.Series
        A boolean mask. Rows whose stamps cannot be read are kept.

    """
    first = _catalog_period_bounds(df[columns[0]], end=False)
    after_last = _catalog_period_bounds(df[columns[1]], end=True)
    overlap = (first <= pd.Timestamp(stop)) & (after_last > pd.Timestamp(start))
    unknown = first.isna() | after_last.isna()
    if unknown.any():
        logger.warning(
            f"{int(unknown.sum())} of {len(df)} catalogue rows have no readable "
            f"{columns} time stamps: they are kept"
        )
    return overlap | unknown


def _merge_variable_datasets(datasets: list[xr.Dataset]) -> xr.Dataset:
    """Merge one dataset per variable, dropping scalar variables that conflict.

    Per-variable files often carry a scalar coordinate that differs between them,
    e.g. ``height`` 1.5 m for air temperature and 10 m for wind.
    """
    conflicting = set()
    seen = {}
    for ds in datasets:
        for name, var in ds.variables.items():
            if var.ndim != 0:
                continue
            if name in seen and not seen[name].identical(var):
                conflicting.add(name)
            seen.setdefault(name, var)
    if conflicting:
        logger.info(
            f"Dropping scalar variables that differ between datasets: {sorted(conflicting)}"
        )
    datasets = [ds.drop_vars(conflicting, errors="ignore") for ds in datasets]
    return xr.merge(
        datasets, compat="no_conflicts", join="exact", combine_attrs="drop_conflicts"
    )


class SourceIntakeESM(SourceBase):
    """Source dataset from an intake-esm datastore.

    The datastore is searched with ``query`` plus the requested variables, and,
    when the run period is known, only the files that overlap it are opened. Each
    variable is opened as its own dataset (datastores such as NCI's group them by
    variable), and the datasets are merged.

    Files are opened one dataset at a time with the dask ``processes`` scheduler:
    netCDF4/HDF5 is not thread-safe, and opening many files from threads (as
    intake-esm's ``to_dataset_dict`` does) can fail with ``NetCDF: HDF error``. Load
    the result with the ``processes`` scheduler too, from a script file, before
    writing it: xarray cannot write netCDF from dask arrays under the ``processes``
    scheduler, because its write lock cannot be pickled.

    Needs the ``esm`` extra: ``pip install "rompy[esm]"``.

    """

    model_type: Literal["intake_esm"] = Field(
        default="intake_esm",
        description="Model type discriminator",
    )
    catalog_uri: str | Path = Field(
        description="The URI of the intake-esm datastore (its JSON description)",
    )
    query: dict[str, str | list[str]] = Field(
        default={},
        description=(
            "Search terms for the datastore, e.g. the model, frequency and version. "
            "The variables are added from the data object."
        ),
    )
    xarray_open_kwargs: dict = Field(
        default={"chunks": {}},
        description="Keyword arguments for opening each file with xarray",
    )
    time_columns: tuple[str, str] | None = Field(
        default=("start_time", "end_time"),
        description=(
            "Catalogue columns with each file's first and last period, used to open "
            "only the files in the run period; None to open every file found"
        ),
    )

    def __str__(self) -> str:
        return f"SourceIntakeESM(catalog_uri={self.catalog_uri}, query={self.query})"

    def _datastore(self):
        try:
            import intake_esm
        except ImportError as e:
            raise ImportError(
                "SourceIntakeESM needs the intake-esm package: pip install 'rompy[esm]'"
            ) from e
        return intake_esm.esm_datastore(str(self.catalog_uri))

    def _search(self, variables: list, tslice):
        import intake_esm

        cat = self._datastore()
        query = dict(self.query)
        variable_column = cat.esmcat.aggregation_control.variable_column_name
        if variables:
            query[variable_column] = list(variables)
        found = cat.search(**query)
        if tslice is not None and self.time_columns is not None:
            missing = [c for c in self.time_columns if c not in found.df.columns]
            if missing:
                logger.warning(
                    f"Datastore has no {missing} columns: opening every file found"
                )
            else:
                rows = catalog_rows_in_window(
                    found.df, self.time_columns, tslice.start, tslice.stop
                )
                found = intake_esm.esm_datastore(
                    {"esmcat": found.esmcat.model_dump(), "df": found.df[rows]}
                )
        return found, variable_column

    def _open(self, variables: list | None = None, tslice=None) -> xr.Dataset:
        import dask

        variables = variables or []

        found, variable_column = self._search(variables, tslice)
        keys = sorted(found.keys())
        if not keys:
            raise ValueError(
                f"No datasets in {self.catalog_uri} match {self.query} with variables "
                f"{list(variables)} in the run period"
            )
        per_variable = found.keys_info()[variable_column].value_counts()
        repeated = per_variable[per_variable > 1]
        if not repeated.empty:
            raise ValueError(
                f"More than one dataset for variables {list(repeated.index)} in "
                f"{self.catalog_uri}: {keys}. Refine the query, e.g. with a version."
            )
        logger.info(f"Opening {len(keys)} datasets from {self.catalog_uri}")
        with dask.config.set(scheduler="processes"):
            datasets = [
                found[key](xarray_open_kwargs=self.xarray_open_kwargs).to_dask()
                for key in keys
            ]
        return _merge_variable_datasets(datasets)

    def open(
        self,
        variables: list | None = None,
        filters: Filter | None = None,
        coords: DatasetCoords | None = None,
        **kwargs,
    ) -> xr.Dataset:
        """Return the filtered dataset object.

        Overridden from the base class to search the datastore for the requested
        variables and the files in the time crop of ``filters``.

        """
        tslice = None
        if filters and coords is not None:
            tslice = filters.crop.get(coords.t)
        ds = self._open(variables=variables, tslice=tslice)
        if filters:
            ds = filters(ds)
        return ds


class SourceDatamesh(SourceBase):
    """Source dataset from Datamesh.

    Datamesh documentation: https://docs.oceanum.io/datamesh/index.html

    """

    model_type: Literal["datamesh"] = Field(
        default="datamesh",
        description="Model type discriminator",
    )
    datasource: str = Field(
        description="The id of the datasource on Datamesh",
    )
    token: Optional[str] = Field(
        default=None,
        description="Datamesh API token, taken from the environment if not provided",
    )
    kwargs: dict = Field(
        default={},
        description="Keyword arguments to pass to `oceanum.datamesh.Connector`",
    )

    _query_cache: dict = PrivateAttr(default_factory=dict)

    def __str__(self) -> str:
        return f"SourceDatamesh(datasource={self.datasource})"

    @cached_property
    def connector(self) -> Connector:
        """The Datamesh connector instance."""
        return Connector(token=self.token, **self.kwargs)

    @cached_property
    def coordinates(self) -> xr.Dataset:
        """Return the coordinates of the datasource."""
        return self._open(variables=[], geofilter=None, timefilter=None).coords

    def _geofilter(self, filters: Filter, coords: DatasetCoords) -> dict:
        """The Datamesh geofilter."""
        xslice = filters.crop.get(coords.x)
        yslice = filters.crop.get(coords.y)
        if xslice is None or yslice is None:
            logger.warning(
                f"No slices found for x={coords.x} and/or y={coords.y} in the crop "
                f"filter {filters.crop}, cannot define a geofilter for querying"
            )
            return None

        x0 = min(xslice.start, xslice.stop)
        x1 = max(xslice.start, xslice.stop)
        y0 = min(yslice.start, yslice.stop)
        y1 = max(yslice.start, yslice.stop)
        return dict(type="bbox", geom=[x0, y0, x1, y1])

    def _timefilter(self, filters: Filter, coords: DatasetCoords) -> dict:
        """The Datamesh timefilter."""
        tslice = filters.crop.get(coords.t)
        if tslice is None:
            logger.info(
                f"No time slice found in the crop filter {filters.crop}, "
                "cannot define a timefilter for querying datamesh"
            )
            return None
        return dict(type="range", times=[tslice.start, tslice.stop])

    def _open(self, variables: list, geofilter: dict, timefilter: dict) -> xr.Dataset:
        query = dict(
            datasource=self.datasource,
            variables=variables,
            geofilter=geofilter,
            timefilter=timefilter,
        )
        query_key = dict_to_key(query)
        if query_key in self._query_cache:
            logger.info("Using cached Datamesh query result")
        else:
            logger.info(f"Querying Datamesh datasource '{self.datasource}'")
            logger.debug(f"Datamesh query: {query}")
            self._query_cache[query_key] = self.connector.query(query)
        return self._query_cache[query_key]

    def open(
        self, filters: Filter, coords: DatasetCoords, variables: list = []
    ) -> xr.Dataset:
        """Returns the filtered dataset object.

        This method is overriden from the base class because the crop filters need to
        be converted to a geofilter and timefilter for querying Datamesh.

        """
        ds = self._open(
            variables=variables,
            geofilter=self._geofilter(filters, coords),
            timefilter=self._timefilter(filters, coords),
        )
        if filters:
            ds = filters(ds)
        return ds


class SourceWavespectra(SourceBase):
    """Wavespectra dataset from wavespectra reader."""

    model_type: Literal["wavespectra"] = Field(
        default="wavespectra",
        description="Model type discriminator",
    )
    uri: str | Path = Field(description="Path to the dataset")
    reader: str = Field(
        description="Name of the wavespectra reader to use, e.g., read_swan",
    )
    kwargs: dict = Field(
        default={},
        description="Keyword arguments to pass to the wavespectra reader",
    )

    def __str__(self) -> str:
        return f"SourceWavespectra(uri={self.uri}, reader={self.reader})"

    def _open(self):
        return getattr(wavespectra, self.reader)(self.uri, **self.kwargs)


class SourceTimeseriesCSV(SourceBase):
    """Timeseries source class from CSV file.

    This class should return a timeseries from a CSV file. The dataset variables are
    defined from the column headers, therefore the appropriate read_csv kwargs must be
    passed to allow defining the columns. The time index is defined from column name
    identified by the tcol field.

    """

    model_type: Literal["csv"] = Field(
        default="csv",
        description="Model type discriminator",
    )
    filename: str | Path = Field(description="Path to the csv file")
    tcol: str = Field(
        default="time",
        description="Name of the column containing the time data",
    )
    read_csv_kwargs: dict = Field(
        default={},
        description="Keyword arguments to pass to pandas.read_csv",
    )

    @model_validator(mode="after")
    def validate_kwargs(self) -> "SourceTimeseriesCSV":
        """Validate the keyword arguments."""
        if "parse_dates" not in self.read_csv_kwargs:
            self.read_csv_kwargs["parse_dates"] = [self.tcol]
        if "index_col" not in self.read_csv_kwargs:
            self.read_csv_kwargs["index_col"] = self.tcol
        return self

    def _open_dataframe(self) -> pd.DataFrame:
        """Read the data from the csv file."""
        return pd.read_csv(self.filename, **self.read_csv_kwargs)

    def _open(self) -> xr.Dataset:
        """Interpolate the xyz data onto a regular grid."""
        df = self._open_dataframe()
        ds = xr.Dataset.from_dataframe(df).rename({self.tcol: "time"})
        return ds
