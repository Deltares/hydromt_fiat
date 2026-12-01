"""Geometry component workflows."""

import geopandas as gpd
import xarray as xr

from hydromt_fiat.gis.vector_utils import get_geometry_type
from hydromt_fiat.utils import POINT


def sample_grid_to_geom(
    geom_data: gpd.GeoDataFrame,
    grid_data: xr.DataArray,
    column_name: str,
    method: str,
    all_touched: bool = True,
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

    Returns
    -------
    gpd.GeoDataFrame
        The dataset with the sampled values.
    """
    # Sample based on point data
    geom_type = get_geometry_type(geom_data)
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

    # Add data as a column
    geom_data.loc[:, column_name] = da.values

    # Return the data
    return geom_data
