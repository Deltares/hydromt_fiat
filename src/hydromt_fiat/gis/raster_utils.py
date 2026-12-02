"""Raster utility."""

from typing import Any

import dask.array as dar
import numpy as np
import xarray as xr
from hydromt.gis import utm_crs
from rasterio.warp import calculate_default_transform


def cell_size(
    ds: xr.Dataset | xr.DataArray,
) -> float:
    """Calculate the cell area of the raster."""
    transform = ds.raster.transform
    if ds.raster.crs.is_geographic:
        crs = utm_crs(ds.raster.bounds)
        transform, _, _ = calculate_default_transform(
            ds.raster.crs,
            crs,
            ds.raster.width,
            ds.raster.height,
            *ds.raster.bounds,
        )
    return abs(transform[0] * transform[4])


def check_spatial(ds: xr.Dataset) -> bool:
    """Check whether it's a spatial dataset."""
    try:
        ds.raster.set_spatial_dims()
        ds.raster.res
    except ValueError:
        return False
    else:
        return True


def force_ns(
    ds: xr.Dataset,
) -> xr.Dataset:
    """Force a raster in north-south orientation.

    Parameters
    ----------
    ds : xr.Dataset | xr.DataArray
        The input dataset to check.

    Returns
    -------
    xr.Dataset | xr.DataArray
        Data in north-south orientation.
    """
    if check_spatial(ds) and ds.raster.res[1] > 0:
        ds = ds.raster.flipud()
    return ds


# TODO this is a copy from core, remove when core supports what we need here
def full(
    coords: dict[str, np.ndarray],
    *,
    nodata: float | int = np.nan,
    fill_value: float | int | None = None,
    dtype: type = np.float32,
    dims: tuple[str] | None = None,
    name: str | None = None,
    attrs: dict[str, Any] | None = None,
    crs: dict[str, Any] | int | str | None = None,
    lazy: bool = False,
    chunks: dict[str, int] | None = None,
) -> xr.DataArray:
    """Return a full DataArray based on a geospatial coords dictionary.

    Arguments
    ---------
    coords : dict[str, np.ndarray]
        Coordinates (tick labels) to use for indexing along each dimension (max 3).
        The coordinate sequence should be (dim0, y, x) of which the first is optional.
    nodata : float | int, optional
        No data value for new DataArray, important for reading with e.g. GDAL/ QGIS.
        By default nan.
    fill_value : float | int, optional
        Fill value of the new DataArray. If not provided, the same value as the nodata
        value is used. By default None.
    dtype : type, optional
        Data type, should be provided as a dtype defined by numpy (e.g. np.float32).
        By default np.float32.
    dims : tuple[str], optional
        Name(s) of the data dimension(s), by default None.
    name : str, optional
        DataArray name, by default None.
    attrs : dict[str, Any], optional
        Additional attributes to assign to the DataArray. By default None.
    crs : dict[str, Any] | int | str, optional
        Coordinate Reference System. Accepted is EPSG codes (int or str) and
        proj (str or dict). By default None.
    lazy : bool, optional
        If True return DataArray with a dask rather than numpy array, by default False.
    chunks : dict[str, int], optional
        The chunks of the lazy data array. Only applicable when lazy is set to True.
        By default False.

    Returns
    -------
    da: xr.DataArray
        Newly created DataArray.
    """
    attrs = attrs or {}
    f = dar.full if lazy else np.full
    kwargs = {"chunks": chunks or "auto"} if lazy else {}
    if dims is None:
        dims = tuple([d for d in coords])
    cs = next(iter(coords.values()))  # get first coordinate
    if cs.ndim == 1:
        shape = tuple([coords[dim].size for dim in dims])
    else:  # rotated
        shape = cs.shape
        if hasattr(cs, "dims"):
            dims = cs.dims
    if fill_value is None:
        fill_value = nodata
    data = f(shape=shape, fill_value=fill_value, dtype=dtype, **kwargs)
    da = xr.DataArray(data=data, coords=coords, dims=dims, name=name, attrs=attrs)
    da.raster.set_nodata(nodata)
    da.raster.set_crs(crs)
    return da
