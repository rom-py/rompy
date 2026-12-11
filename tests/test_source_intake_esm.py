"""SourceIntakeESM: datasets from an intake-esm datastore (the ``esm`` extra)."""

import json

import numpy as np
import pandas as pd
import pytest
import xarray as xr

pytest.importorskip("intake_esm")

from rompy.core.data import DataGrid
from rompy.core.filters import Filter
from rompy.core.source import SourceIntakeESM, catalog_rows_in_window
from rompy.core.types import DatasetCoords, Slice

COORDS = DatasetCoords(t="time", x="lon", y="lat")
MONTHS = ["2017-09", "2017-10", "2017-11"]
HEIGHTS = {"uas": 10.0, "tas": 1.5}


@pytest.fixture
def datastore(tmp_path):
    """Monthly files of two variables, each with its own scalar height coordinate.

    Every file is listed twice, as in NCI catalogues: under ``latest`` and under a
    dated version.
    """
    lat = np.array([-20.0, -19.0, -18.0])
    lon = np.array([146.0, 147.0, 148.0, 149.0])
    rows = []
    for var, height in HEIGHTS.items():
        for month in MONTHS:
            start = pd.Timestamp(month)
            time = pd.date_range(start, start + pd.offsets.MonthEnd(1), freq="6h")
            values = np.full((time.size, lat.size, lon.size), float(start.month))
            ds = xr.Dataset(
                {var: (("time", "lat", "lon"), values)},
                coords={"time": time, "lat": lat, "lon": lon, "height": height},
            )
            path = tmp_path / f"{var}_{start:%Y%m}.nc"
            ds.to_netcdf(path)
            stamp = f"{start:%Y%m}"
            for version in ("latest", "v20250528"):
                rows.append(
                    {
                        "path": str(path),
                        "variable_id": var,
                        "version": version,
                        "start_time": stamp,
                        "end_time": stamp,
                        "time_range": f"{stamp}-{stamp}",
                    }
                )
    pd.DataFrame(rows).to_csv(tmp_path / "catalog.csv", index=False)
    esmcat = {
        "esmcat_version": "0.1.0",
        "id": "test",
        "description": "synthetic datastore",
        "catalog_file": str(tmp_path / "catalog.csv"),
        "attributes": [{"column_name": c} for c in ("variable_id", "version")],
        "assets": {"column_name": "path", "format": "netcdf"},
        "aggregation_control": {
            "variable_column_name": "variable_id",
            "groupby_attrs": ["variable_id", "version"],
            "aggregations": [
                {
                    "type": "join_existing",
                    "attribute_name": "time_range",
                    "options": {"dim": "time"},
                }
            ],
        },
    }
    uri = tmp_path / "catalog.json"
    uri.write_text(json.dumps(esmcat))
    return str(uri)


def test_variables_are_merged_from_their_own_datasets(datastore):
    source = SourceIntakeESM(catalog_uri=datastore, query={"version": "latest"})
    ds = source.open(variables=["uas", "tas"], filters=Filter(), coords=COORDS)
    assert set(ds.data_vars) == {"uas", "tas"}
    # The scalar height differs between the variables (10 m and 1.5 m): dropped
    assert "height" not in ds.variables
    steps = sum(
        pd.date_range(m, pd.Timestamp(m) + pd.offsets.MonthEnd(1), freq="6h").size
        for m in MONTHS
    )
    assert ds.time.size == steps
    assert ds.time.to_index().is_monotonic_increasing


def test_the_run_window_selects_the_files_to_open(datastore):
    source = SourceIntakeESM(catalog_uri=datastore, query={"version": "latest"})
    crop = Filter()
    crop.crop.update({"time": Slice(start="2017-10-05T00:00", stop="2017-10-06T00:00")})
    ds = source.open(variables=["uas"], filters=crop, coords=COORDS)
    assert ds.time.min() == pd.Timestamp("2017-10-05")
    assert ds.time.max() == pd.Timestamp("2017-10-06")
    # intake-esm records the files it aggregated: only October's was opened
    assert ds.attrs["intake_esm_attrs:time_range"] == "201710-201710"


def test_catalog_rows_in_window_covers_whole_periods():
    rows = pd.DataFrame(
        {
            "start_time": ["201709", "201710", "201711", "2017", "2017100100"],
            "end_time": ["201709", "201710", "201711", "2017", "2017100105"],
        }
    )
    mask = catalog_rows_in_window(
        rows,
        ("start_time", "end_time"),
        pd.Timestamp("2017-09-30T18:00"),
        pd.Timestamp("2017-10-01T03:00"),
    )
    # September ends at Oct 1 00:00, so 18:00 on Sep 30 is inside it
    assert mask.tolist() == [True, True, False, True, True]


def test_catalog_rows_in_window_reads_stamps_loaded_as_floats():
    # A column of stamps with a blank is read by pandas as float64 (201709.0), as
    # in NCI's barra2-ob53 datastore. The blank row is kept: its period is unknown.
    rows = pd.DataFrame(
        {
            "start_time": [201709.0, 201710.0, 201711.0, np.nan],
            "end_time": [201709.0, 201710.0, 201711.0, np.nan],
        }
    )
    mask = catalog_rows_in_window(
        rows,
        ("start_time", "end_time"),
        pd.Timestamp("2017-10-05"),
        pd.Timestamp("2017-10-06"),
    )
    assert mask.tolist() == [False, True, False, True]


def test_two_datasets_for_one_variable_are_an_error(datastore):
    source = SourceIntakeESM(catalog_uri=datastore)
    with pytest.raises(ValueError, match="version"):
        source.open(variables=["uas"], filters=Filter(), coords=COORDS)


def test_a_search_with_no_match_is_an_error(datastore):
    source = SourceIntakeESM(catalog_uri=datastore, query={"version": "v1900"})
    with pytest.raises(ValueError, match="No datasets"):
        source.open(variables=["uas"], filters=Filter(), coords=COORDS)


def test_datagrid_reads_and_crops_an_esm_source(datastore):
    grid = DataGrid(
        source={
            "model_type": "intake_esm",
            "catalog_uri": datastore,
            "query": {"version": "latest"},
        },
        variables=["uas", "tas"],
        coords=COORDS,
        filter={
            "crop": {
                "lon": {"start": 146.5, "stop": 148.5},
                "time": {"start": "2017-11-01", "stop": "2017-11-02"},
            }
        },
    )
    ds = grid.ds
    np.testing.assert_array_equal(ds.lon, [147.0, 148.0])
    assert set(ds.data_vars) == {"uas", "tas"}
    np.testing.assert_array_equal(np.unique(ds.tas), [11.0])
