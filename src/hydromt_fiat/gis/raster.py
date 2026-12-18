"""Raster functions."""

import logging
import math
from itertools import product
from threading import Lock

import dask
import dask.array as dar
import geopandas as gpd
import numpy as np
import xarray as xr
from affine import Affine
from hydromt.model.processes.grid import grid_from_rasterdataset
from rasterio import features
from rasterio.enums import MergeAlg

from hydromt_fiat.gis.raster_utils import force_ns, full
from hydromt_fiat.gis.vector_utils import get_geometry_type
from hydromt_fiat.utils import GEOMETRY

__all__ = ["expand_raster_to_bounds"]

_rasterize_lock = Lock()

logger = logging.getLogger(f"hydromt.{__name__}")


def expand_raster_to_bounds(
    ds: xr.Dataset,
    bbox: tuple[float] | np.ndarray,
) -> xr.Dataset:
    """Expand a raster to (beyond) the borders of a bounding box.

    When expanded, the new raster will be aligned with the old one.

    Parameters
    ----------
    da : xr.Dataset
        The input raster dataset.
    bounds : tuple[float] | np.ndarray
        The bounds to which to expand the raster.

    Returns
    -------
    xr.Dataset
        An expanded raster.
    """
    logger.info("Checking raster extent versus region bounding box")
    # Get some metadata
    old_bounds = [round(float(item), 4) for item in ds.raster.bounds]
    bounds = list(ds.raster.bounds)
    shape = [ds[ds.raster.x_dim].size, ds[ds.raster.y_dim].size]

    check = False
    for idx in range(4):
        if not idx // 2:  # Minimum side (xmin, ymin)
            side_check = bounds[idx] <= bbox[idx]
            sign = -1
        else:  # Maximum sides (xmax, ymax)
            side_check = bounds[idx] >= bbox[idx]
            sign = 1
        if side_check:  # It checks out, so return
            continue
        check = True
        offset = abs(bounds[idx] - bbox[idx])
        offset = math.ceil(offset / abs(ds.raster.res[idx % 2]))
        bounds[idx] += offset * abs(ds.raster.res[idx % 2]) * sign
        shape[idx % 2] += offset

    if not check:
        return ds

    # Some logging
    logger.warning("Raster smaller than the region bounding box")

    # Metadata for building the geotransform
    dx, dy = ds.raster.res
    xsign = int(dx / abs(dx))
    ysign = int(dy / abs(dy))
    # New geotransform
    new_transform = Affine(
        dx,
        ds.raster.rotation,
        bounds[(1 - xsign)],
        ds.raster.rotation,
        dy,
        bounds[(1 - ysign) + 1],
    )
    bounds_repr = [round(float(item), 4) for item in bounds]
    logger.info(f"Expanding raster from {old_bounds} to {bounds_repr}")
    # Reproject the data to the new transform
    ds = ds.raster.reproject(
        dst_transform=new_transform,
        dst_width=shape[0],
        dst_height=shape[1],
        method="nearest",  # Same resolution and location, so nearest is the way to go
    )
    return ds


def merge_rasters(
    dataarrays: list[xr.DataArray],
    grid_like: xr.Dataset | xr.DataArray | None = None,
) -> xr.Dataset:
    """Merge multiple DataArrays into one.

    Parameters
    ----------
    dataarrays : list[xr.DataArray]
        The dataarrays.
    grid_like : xr.Dataset | xr.DataArray
        The data to which the dataarrays are reprojected to.

    Returns
    -------
    xr.Dataset
        The resulting merge dataset.
    """
    # if no grid_like, take the first of the arrays
    if grid_like is None:
        logger.debug("No grid_like provided, using the first data array")
        grid_like = dataarrays[0]
    logger.debug(f"Merging {len(dataarrays)} data arrays")

    # Set to a dataset as this is need for from_rasterdataset
    if not isinstance(grid_like, xr.Dataset):
        grid_like = grid_like.to_dataset()

    # Reproject if necessary
    for idx, da in enumerate(dataarrays):
        dataarrays[idx] = grid_from_rasterdataset(grid_like=grid_like, ds=da)

    ds = xr.merge(dataarrays)
    ds.attrs = {}  # Ensure that the dataset doesnt copy a merged instance of
    # the data variables' attributes

    # Return the data
    return ds


def _rasterize_chunk(
    gdf: gpd.GeoDataFrame,
    column: str,
    bounds: tuple[float, ...],
    shape: tuple[int, int],
    transform: tuple[float, ...],
    dtype: np.floating | np.integer,
    nodata: float | int,
    all_touched: bool = False,
    merge_alg: MergeAlg = MergeAlg.add,
):
    """Rasterize geometry data into a chunk of the grid."""
    # Candidate geometries
    found = list(gdf.sindex.intersection(bounds))

    # If nothing found return directly
    if not found:
        return np.full(shape=shape, fill_value=nodata, dtype=dtype)

    # If found, select the geometries
    geometries = gdf.iloc[found]
    # Create a mapping of geometries and values
    geometry_values = zip(
        geometries.geometry,
        geometries[column],
        strict=False,
    )
    # Burn in with rasterio
    # TODO sadly, rasterio's memory dataset is not thread safe (GDAL), so this is needed
    with _rasterize_lock:
        burned = features.rasterize(
            shapes=geometry_values,
            out_shape=shape,
            fill=nodata,
            transform=transform,
            dtype=dtype,
            all_touched=all_touched,
            merge_alg=merge_alg,
        )
    # Return the burned in values
    return burned


def _rasterize_lazy(
    geom: gpd.GeoDataFrame,
    column: str,
    da_like: xr.DataArray | xr.Dataset,
    all_touched: bool = False,
    merge_alg: MergeAlg = MergeAlg.add,
) -> xr.DataArray:
    """Rasterize geometry data lazily.

    Parameters
    ----------
    geom : gpd.GeoDataFrame
        The geometry data.
    column : str
        The column of the geometry data from which to take the values to burn in.
    da_like : xr.DataArray | xr.Dataset
        The definition of the dataset to burn the values in.
    all_touched : bool, optional
        Whether or not to cover all cells touched by the geometries, by default False.
    merge_alg : MergeAlg, optional
        The method of which to merge values when rasterizing values into the same
        cell, choose between 'add' and 'replace'. By default 'add'.

    Returns
    -------
    xr.DataArray
        The DataArray with burned in values (lazy).
    """
    # Build the spatial index once
    _ = geom.sindex

    # Some raster metadata
    dtype = da_like.dtype
    gtf = da_like.raster.transform
    nodata = da_like.raster.nodata

    # Sort the dim indices
    ydim = da_like.raster.y_dim
    xdim = da_like.raster.x_dim
    yi = da_like.dims.index(ydim)
    xi = da_like.dims.index(xdim)
    yi = int(yi > xi)
    xi = abs(yi - 1)

    # Get the chunks
    y_chunks = da_like.chunksizes[ydim]
    x_chunks = da_like.chunksizes[xdim]

    # Trackers during iteration
    _m = 0
    _n = 0
    blocks = []
    row = []
    shape = [0, 0]
    x0 = 0
    y0 = 0
    # Loop through all chunks
    for ny, nx in product(y_chunks, x_chunks):
        # Get the chunk coordinates
        yvals = da_like[ydim].values[y0 : y0 + ny]
        xvals = da_like[xdim].values[x0 : x0 + nx]

        # Get the chunks bounds, shape and transform
        bounds = (
            xvals.min() - 0.5 * abs(gtf[0]),
            yvals.min() - 0.5 * abs(gtf[4]),
            xvals.max() + 0.5 * abs(gtf[0]),
            yvals.max() + 0.5 * abs(gtf[4]),
        )
        shape[yi] = ny
        shape[xi] = nx
        transform = Affine(gtf[0], gtf[1], bounds[0], gtf[3], gtf[4], bounds[3])

        # Add the delayed function call on the chunk
        delayed = dask.delayed(_rasterize_chunk)(
            geom,
            column,
            bounds,
            tuple(shape),
            transform,
            dtype,
            nodata,
            all_touched,
            merge_alg,
        )
        # Append the call to the row
        row.append(dar.from_delayed(delayed, shape=tuple(shape), dtype=dtype))
        x0 += nx
        _n += 1

        # One row has passed
        if _n == len(x_chunks):
            _n = 0
            blocks.append(row)
            row = []
            x0 = 0
            y0 += y_chunks[_m]
            _m += 1

    # Set the coords and dims correctly
    dims = [None, None]
    dims[xi] = xdim
    dims[yi] = ydim
    coords = {d: da_like[d].values for d in dims}
    # Create the outgoing data array
    dask_array = dar.block(blocks)
    da = xr.DataArray(
        data=dask_array,
        coords=coords,
        dims=dims,
        name=da_like.name,
        attrs=da_like.attrs,
    )

    # Return the dataarray
    return da


def rasterize(
    geom: gpd.GeoDataFrame,
    column: str,
    ds_like: xr.DataArray | xr.Dataset,
    *,
    dtype: np.floating | np.integer = np.float32,
    nodata: float | int = np.nan,
    fill_value: float | int = np.nan,
    all_touched: bool = False,
    method: str = "add",
    centroid: bool = False,
    lazy: bool = False,
) -> xr.DataArray:
    """Rasterize geometrie column value into a data array.

    This will be a newly created data array based on a similar raster (`ds_like`).

    Parameters
    ----------
    geom : gpd.GeoDataFrame
        The geometry data.
    column : str
        The column values to rasterize.
    ds_like : xr.DataArray | xr.Dataset
        The blueprint data array.
    dtype : np.floating | np.integer, optional
        The data type of the output data array, by default np.float32.
    nodata : float | int, optional
        The nodata value, by default np.nan.
    fill_value : float | int, optional
        The fill value. This value is ignored when `method` is set to 'add'.
        By default np.nan.
    all_touched : bool, optional
        Whether to add the value to every cell touched by the geometry or only when the
        centroid of the geometry is covered by the geometry. By default True.
    method : str, optional
        The method of which to merge values when rasterizing values into the same
        cell, choose between 'add' and 'replace'. By default 'add'.
    centroid : bool, optional
        Whether to rasterize based purely on the centroids of the geometries, this only
        applies to dataset of which the geometry type is not `point`. By default False.
    lazy: : bool, optional
        Whether to lazily rasterize the data with the help op dask. Normally, even
        with a dask array as data in the dataarray, data is rasterized in memory,
        which results in a dataarray that will have a numpy array as data instead of
        a dask array. This option allows for real lazy rasterization. However, it
        is experimental, use with caution.

    Returns
    -------
    xr.DataArray
        The resulting rasterized data.
    """
    if column not in geom.columns:
        raise ValueError(f"'{column}' column not found in exposure geometry data")
    logger.debug(f"Rasterizing '{column}' (method: {method}, lazy: {lazy})")

    # Check whether centroids are requested
    if centroid and get_geometry_type(geom) != 0:
        geom = geom[[column, GEOMETRY]].copy()
        geom.loc[:, GEOMETRY] = geom.centroid

    # Adjust nodata value based on rasterization method
    temp_nodata = nodata
    if method == "add":
        temp_nodata = 0
        fill_value = 0
    # Get the chunk from the data
    chunks = (
        ds_like.data.chunksize
        if (hasattr(ds_like, "data") and hasattr(ds_like.data, "chunksize"))
        else None
    )
    # Create the new data array based on the existing raster definition
    da = full(
        coords={d: ds_like[d].values for d in ds_like.dims},
        nodata=temp_nodata,
        fill_value=fill_value,
        dtype=dtype,
        crs=ds_like.raster.crs,
        name="data",
        lazy=True,
        chunks=chunks,
    )
    da = force_ns(da)
    # Rasterize it
    if not lazy:
        da = da.raster.rasterize(
            geom,
            col_name=column,
            nodata=temp_nodata,
            all_touched=all_touched,
            dtype=dtype,
            merge_alg=getattr(MergeAlg, method),
        )
    else:
        da = _rasterize_lazy(
            geom,
            column=column,
            da_like=da,
            all_touched=all_touched,
            merge_alg=getattr(MergeAlg, method),
        )

    # Return the nodata setting to the one provided
    da = da.raster.mask_nodata(nodata)

    # Return the rasterized data
    return da
