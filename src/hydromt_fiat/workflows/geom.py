"""Geometry component workflows."""

import geopandas as gpd
import pandas as pd
import xarray as xr

from hydromt_fiat.gis.vector import spatial_dimensions
from hydromt_fiat.gis.vector_utils import get_geometry_type
from hydromt_fiat.utils import (
    AREA__SQM,
    DISTRIBUTE,
    GEOMETRY,
    INDEX,
    POINT,
    SQUARE__ID,
    VALUE,
)
from hydromt_fiat.workflows.utils import process_table


def _sample(
    geom_data: gpd.GeoDataFrame,
    grid_data: xr.DataArray,
    geom_type: int,
    method: str,
    all_touched: bool = True,
) -> pd.Series:
    """Sample grid cell value to geometries."""
    if geom_type == 0:
        ds = grid_data.raster.sample(geom_data)
    # Sample based on centroids
    elif geom_type != 0 and method == POINT:
        ds = grid_data.raster.sample_geoms(
            geom_data,
            sampling_strategy="centroid",
            stats="mean",
        )
    # Do actual zonal statistics
    else:
        ds = grid_data.raster.zonal_stats(
            geom_data,
            stats=method,
            all_touched=all_touched,
        )
    # Convert to squeezed data array
    da = ds.to_dataarray().squeeze()
    return pd.Series(index=da.index.values, data=da.values)


def _distribute(
    geom_data: gpd.GeoDataFrame,
    grid_data: xr.DataArray,
    geom_type: int,
) -> pd.Series:
    """Distribute grid cell values over geometries."""
    # Setup the vector grid
    vg = grid_data.raster.vector_grid()
    vg[SQUARE__ID] = range(len(vg))
    vg.loc[:, VALUE] = _sample(vg, grid_data, geom_type=2, method=POINT)

    # Do an overlay of the vector grid with the geometries
    overlap = geom_data.reset_index(names=f"_{INDEX}").overlay(vg, how="intersection")
    overlap.loc[:, AREA__SQM] = spatial_dimensions(overlap)
    # Transform that into weights
    total_area = overlap.groupby(SQUARE__ID)[AREA__SQM].transform("sum")
    weight = overlap[AREA__SQM] / total_area
    # Multiple the value with the weight
    overlap[VALUE] *= weight

    # Return the summed values based on index
    return overlap.groupby(f"_{INDEX}")[VALUE].sum()


def sample_grid_to_geom(
    geom_data: gpd.GeoDataFrame,
    grid_data: xr.DataArray,
    column_name: str,
    method: str,
    all_touched: bool = True,
    fill_value: float | int = 0,
    select: str | None = None,
) -> gpd.GeoDataFrame:
    """Sample grid data to geometries.

    Parameters
    ----------
    geom_data : gpd.GeoDataFrame
        The geometry data.
    grid_data : xr.DataArray
        The grid data.
    column_name : str
        The column name of the sampled values.
    method : str
        The method of sampling the data. If the method is not set to 'point' and the
        geometry data is not of data type point, the method is forwarded to the
        `zonal_stats` method from hydromt. By default 'point'.
    all_touched : bool, optional
        Whether to use all cells touched by the geometry when calculating the zonal
        statistics. This is only applicable when the goemetry data is not point data
        and method is not set 'point'. By default True.
    fill_value : float | int, optiona
        The fill value for all entries that were not selected by `select`.
        By default 0.
    select : str, optional
        Query to select entries to sample the grid data to. By default None.

    Returns
    -------
    gpd.GeoDataFrame
        The dataset with the sampled values.
    """
    # Sample based on point data
    geom_type = get_geometry_type(geom_data)
    # Process based on the select kwargs
    selected = process_table(
        table=geom_data,
        transpose=False,
        select=select,
    )[[GEOMETRY]]

    # Distribute the data
    if method == DISTRIBUTE:
        values = _distribute(
            geom_data=selected,
            grid_data=grid_data,
            geom_type=geom_type,
        )
    # Or sample the data
    else:
        values = _sample(
            geom_data=selected,
            grid_data=grid_data,
            geom_type=geom_type,
            method=method,
            all_touched=all_touched,
        )

    # Add data as a column
    geom_data.loc[:, column_name] = values
    # Fill no data values
    geom_data.loc[:, column_name] = geom_data[column_name].fillna(fill_value)

    # Return the data
    return geom_data
