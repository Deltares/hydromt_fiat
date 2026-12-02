import re
from pathlib import Path
from typing import Callable

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
import xarray as xr
from hydromt import DataCatalog
from hydromt.gis import full
from hydromt.readers import open_nc

from hydromt_fiat.utils import (
    COST__TYPE,
    CURVE,
    DAMAGE,
    IMPACT__TYPE,
    OBJECT__TYPE,
    create_query,
)
from hydromt_fiat.workflows.interp import combine_1d_to_nd


## Data from the data catalog
@pytest.fixture
def buildings_data(
    build_data_catalog: DataCatalog, build_region_small: gpd.GeoDataFrame
) -> gpd.GeoDataFrame:
    gdf = build_data_catalog.get_geodataframe("buildings", geom=build_region_small)
    return gdf


@pytest.fixture(scope="session")
def buildings_link_table(build_data_catalog: DataCatalog) -> pd.DataFrame:
    df = build_data_catalog.get_dataframe("buildings_link")
    return df


@pytest.fixture(scope="session")
def exposure_cost_table(global_data_catalog: DataCatalog) -> pd.DataFrame:
    df = global_data_catalog.get_dataframe("jrc_damage")
    return df


@pytest.fixture(scope="session")
def exposure_cost_table_processed(exposure_cost_table: pd.DataFrame) -> pd.DataFrame:
    query = create_query(**{"country": "World"})
    exposure_cost_table = exposure_cost_table.query(query)
    exposure_cost_table = exposure_cost_table.T.reset_index(names=COST__TYPE)
    return exposure_cost_table


@pytest.fixture
def exposure_grid_data_ind(
    build_data_catalog: DataCatalog, build_region_small: gpd.GeoDataFrame
) -> xr.DataArray:
    ds = build_data_catalog.get_rasterdataset(
        "industrial_content",
        geom=build_region_small,
    )
    return ds


@pytest.fixture
def exposure_grid_link(build_data_catalog: DataCatalog) -> pd.DataFrame:
    df = build_data_catalog.get_dataframe("exposure_grid_link")
    return df


@pytest.fixture
def exposure_grid_cat_table(build_data_catalog: DataCatalog) -> pd.DataFrame:
    df = build_data_catalog.get_dataframe("category_values")
    return df


@pytest.fixture
def hazard_event_data(
    build_data_catalog: DataCatalog, build_region_small: gpd.GeoDataFrame
) -> xr.DataArray:
    ds = build_data_catalog.get_rasterdataset("flood_event", geom=build_region_small)
    return ds


@pytest.fixture
def hazard_event_data_highres(
    build_data_catalog: DataCatalog,
    build_region_small: gpd.GeoDataFrame,
) -> xr.DataArray:
    ds = build_data_catalog.get_rasterdataset(
        "flood_event_highres",
        geom=build_region_small,
    )
    return ds


@pytest.fixture(scope="session")
def vulnerability_curve1(build_data_catalog: DataCatalog) -> pd.DataFrame:
    return build_data_catalog.get_dataframe("curve1")


@pytest.fixture(scope="session")
def vulnerability_curve2(build_data_catalog: DataCatalog) -> pd.DataFrame:
    return build_data_catalog.get_dataframe("curve2")


@pytest.fixture
def vulnerability_data(global_data_catalog: DataCatalog) -> pd.DataFrame:
    df = global_data_catalog.get_dataframe("jrc_curves")
    assert len(df) != 0
    return df


@pytest.fixture
def vulnerability_data_row_oriented(vulnerability_data) -> pd.DataFrame:
    vulnerability_data = vulnerability_data.transpose()
    vulnerability_data.columns = vulnerability_data.iloc[0]
    vulnerability_data = vulnerability_data.drop(0)
    return vulnerability_data


@pytest.fixture
def vulnerability_link(global_data_catalog: DataCatalog) -> pd.DataFrame:
    df = global_data_catalog.get_dataframe("jrc_curves_link")
    assert len(df) != 0
    return df


@pytest.fixture
def vulnerability_link_alt(global_data_catalog: DataCatalog) -> pd.DataFrame:
    df = global_data_catalog.get_dataframe("jrc_curves_link_alt")
    assert len(df) != 0
    return df


## Data from a prebuild model
@pytest.fixture
def exposure_vector_data_alt(model_data_clipped_path: Path) -> gpd.GeoDataFrame:
    p = Path(model_data_clipped_path, "exposure", "buildings_alt.fgb")
    assert p.is_file()
    gdf = gpd.read_file(p)
    assert len(gdf) != 0
    return gdf


@pytest.fixture
def exposure_vector_data_link(
    exposure_vector_clipped_for_damamge: gpd.GeoDataFrame,
) -> gpd.GeoDataFrame:
    exposure_vector_clipped_for_damamge = exposure_vector_clipped_for_damamge.drop(
        [
            "object_id",
            "fn_damage_structure",
            "fn_damage_content",
        ],
        axis=1,
    )
    return exposure_vector_clipped_for_damamge


@pytest.fixture
def vulnerability_curves_alt(model_data_path: Path) -> xr.Dataset:
    p = Path(model_data_path, "curves_alt.nc")
    assert p.is_file()
    ds = open_nc(p)
    assert len(ds) != 0
    return ds


@pytest.fixture(scope="session")
def vulnerability_identifiers_alt(model_data_path: Path) -> xr.Dataset:
    p = Path(model_data_path, "curves_alt_id.nc")
    assert p.is_file()
    ds = open_nc(p)
    assert len(ds) != 0
    return ds


@pytest.fixture(scope="session")
def vulnerability_identifiers_alt_df(
    vulnerability_identifiers_alt: xr.Dataset,
) -> pd.DataFrame:
    ds = vulnerability_identifiers_alt
    # Translate to pandas dataframe and reset the multiindex
    df = ds["curve_default"].to_dataframe().reset_index()

    # Substitute the column names by generic ones
    pattern = re.compile("(.*)_default")
    default_col_names = [pattern.findall(item)[0] for item in df.columns]
    df = df.rename(dict(zip(df.columns, default_col_names)), axis=1)
    df = df.dropna(subset=CURVE, how="any")
    return df


## Extra data structure
@pytest.fixture
def depth_curves() -> xr.DataArray:
    # One dimensional (depth) curves with a hazard type on the index
    da = xr.DataArray(
        np.array([[0, 0.5, 1], [0, 0.2, 0.8]]).T,
        dims=("depth_d", "curve_d"),
        coords={"depth_d": [0.0, 1.0, 2.0], "curve_d": ["a", "b"]},
        name="d",
    )
    da["depth_d"].attrs["type"] = "water_depth"
    return da


@pytest.fixture
def duration_curves() -> xr.DataArray:
    # One dimensional (duration) curves with a hazard type on the index
    da = xr.DataArray(
        np.array([[0, 1], [0, 0.5]]).T,
        dims=("duration_t", "curve_t"),
        coords={"duration_t": [0.0, 10.0], "curve_t": ["a", "b"]},
        name="t",
    )
    da["duration_t"].attrs["type"] = "duration"
    return da


@pytest.fixture
def interp_axes() -> list[np.ndarray]:
    return [np.array([0.0, 1.0, 2.0]), np.array([0.0, 10.0])]


@pytest.fixture
def interp_geometric(
    interp_axes: list[np.ndarray],
    interp_values: list[np.ndarray],
) -> Callable[[list[np.ndarray]], np.ndarray]:
    # The geometric combination of the 1D curves as a function of a grid
    def _factory(grid: list[np.ndarray]) -> np.ndarray:
        return combine_1d_to_nd(interp_axes, interp_values, rule="geometric", grid=grid)

    return _factory


@pytest.fixture
def interp_values() -> list[np.ndarray]:
    return [np.array([[0.0, 0.5, 1.0]]), np.array([[0.0, 1.0]])]


@pytest.fixture
def prepped_aggr_data(exposure_vector_clipped: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    # Keep only floating point columns
    data: gpd.GeoDataFrame = exposure_vector_clipped.select_dtypes(
        include=[float, "geometry"],
    )
    # Return the data
    return data


@pytest.fixture(scope="session")
def rotated_grid() -> xr.DataArray:
    # Create coordinates
    yc = xr.DataArray(data=np.array([[2.0, 1.5], [1.0, 0.5]]), dims=["y", "x"])
    xc = xr.DataArray(data=np.array([[0.5, 1.5], [0.0, 1.0]]), dims=["y", "x"])
    # Build using 'full' from core
    da = full(coords={"yc": yc, "xc": xc}, nodata=-1, crs=4326)
    return da


@pytest.fixture
def sample_grid() -> xr.DataArray:
    # Cell values increase from 0 to 99, row by row starting at the top left
    da = xr.DataArray(
        data=np.arange(100, dtype=float).reshape(10, 10),
        coords={
            "y": np.arange(9.5, 0.0, -1),
            "x": np.arange(0.5, 10.0, 1),
        },
        dims=("y", "x"),
        name="foo",
    )
    da.raster.set_crs(4326)
    da.raster.set_nodata(-9999)
    return da


@pytest.fixture
def vulnerability_identifiers_dummy() -> pd.DataFrame:
    df = pd.DataFrame(
        {
            OBJECT__TYPE: ["foo"],
            IMPACT__TYPE: ["damage"],
            CURVE: ["c1"],
        }
    )
    return df


@pytest.fixture
def vulnerability_nd_identifiers() -> pd.DataFrame:
    return pd.DataFrame(
        {
            OBJECT__TYPE: ["res", "com"],
            IMPACT__TYPE: [DAMAGE, DAMAGE],
            CURVE: ["a", "b"],
        }
    )
