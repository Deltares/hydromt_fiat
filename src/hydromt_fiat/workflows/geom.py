"""Geometry component workflows."""

import logging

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

__all__ = ["sample_grid_to_geom"]

logger = logging.getLogger(f"hydromt.{__name__}")


def _distribute_points(
    geom_data: gpd.GeoDataFrame,
    grid_data: xr.DataArray,
) -> pd.Series:
    """Distribute values over a point dataset."""
    # Explode the data, to make sure it is of POINT geometry type
    points = geom_data.reset_index(names=f"_{INDEX}").explode(ignore_index=True)
    points = points.to_crs(grid_data.raster.crs)

    # One cell per point, -1 when outside the grid
    points[SQUARE__ID] = grid_data.raster.xy_to_idx(
        points.geometry.x.values, points.geometry.y.values, mask_outside=True
    )
    points = points[points[SQUARE__ID] != -1].copy()

    # Nodata cells become NaN and are skipped by the final sum
    cells = grid_data.where(grid_data != grid_data.raster.nodata).values.ravel()
    points[VALUE] = cells[points[SQUARE__ID].to_numpy()]

    # Equal share: cell value divided by the number of points in that cell
    points[VALUE] /= points.groupby(SQUARE__ID)[SQUARE__ID].transform("size")

    # Return the summed values based on index
    return points.groupby(f"_{INDEX}")[VALUE].sum()


def _distribute(
    geom_data: gpd.GeoDataFrame,
    grid_data: xr.DataArray,
    geom_type: int,
) -> pd.Series:
    """Distribute grid cell values over geometries."""
    if geom_type == 0:
        return _distribute_points(geom_data=geom_data, grid_data=grid_data)

    # Setup the vector grid
    vg = grid_data.raster.vector_grid()
    vg[SQUARE__ID] = range(len(vg))
    vg.loc[:, VALUE] = grid_data.values.ravel()

    # Do an overlay of the vector grid with the geometries
    geom_data = geom_data.to_crs(vg.crs).reset_index(names=f"_{INDEX}")
    overlap = geom_data.overlay(vg, how="intersection")
    overlap.loc[:, AREA__SQM] = spatial_dimensions(overlap)
    # Transform that into weights
    total_area = overlap.groupby(SQUARE__ID)[AREA__SQM].transform("sum")
    weight = overlap[AREA__SQM] / total_area
    # Multiple the value with the weight
    overlap[VALUE] *= weight

    # Return the summed values based on index
    return overlap.groupby(f"_{INDEX}")[VALUE].sum()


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
    logger.info(f"Sampling with method: '{method}'")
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
    values = values.reindex(geom_data.index)
    # Fill no data values
    n_empty = int(values.isna().sum())
    if n_empty > 0:
        logger.warning(
            f"{n_empty} features have no sampled value in '{column_name}', "
            f"filled with {fill_value}"
        )
    geom_data.loc[:, column_name] = values.fillna(fill_value)

    # Return the data
    return geom_data
