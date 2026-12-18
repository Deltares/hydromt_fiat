import logging

import geopandas as gpd
import numpy as np
import pytest
import xarray as xr
from affine import Affine
from rasterio.enums import MergeAlg
from shapely.geometry import box

from hydromt_fiat.gis.raster import (
    _rasterize_chunk,
    _rasterize_lazy,
    expand_raster_to_bounds,
    merge_rasters,
    rasterize,
)


def test_expand_raster_to_bounds(
    caplog: pytest.LogCaptureFixture,
    raster: xr.DataArray,
):
    foo = raster()
    caplog.set_level(logging.INFO)
    # Assert current attibutes
    np.testing.assert_array_almost_equal(
        foo.raster.bounds,
        [0.0, 0.0, 10.0, 10.0],
        decimal=1,
    )

    # Call the function
    da = expand_raster_to_bounds(
        ds=foo,
        bbox=(-5.0, -5.0, 10.0, 20.0),  # Double the height, bit extra on the minimum
    )

    # Assert the output
    np.testing.assert_array_almost_equal(
        da.raster.bounds,
        [-5.0, -5.0, 10.0, 20.0],
        decimal=1,
    )
    assert da.shape == (25, 15)
    assert np.array_equal(da.values[10:20, 5:15], np.ones((10, 10)))
    assert np.array_equal(da.values[:10, 5:15], np.ones((10, 10)) * -9999)
    # No extrapolation so, fields with data should still be 10 by 10
    assert da.where(da == 1, drop=True).shape == (10, 10)
    assert "Checking raster extent versus region bounding box" in caplog.text
    assert "Raster smaller than the region bounding box" in caplog.text


def test_expand_raster_to_bounds_nothing(
    caplog: pytest.LogCaptureFixture,
    raster: xr.DataArray,
):
    foo = raster()
    caplog.set_level(logging.INFO)
    # Assert current attibutes
    np.testing.assert_array_almost_equal(
        foo.raster.bounds,
        [0.0, 0.0, 10.0, 10.0],
        decimal=1,
    )

    # Call the function
    da = expand_raster_to_bounds(
        ds=foo,
        bbox=(0.0, 0.0, 10.0, 10.0),  # Same extent
    )

    # Assert the output
    np.testing.assert_array_almost_equal(
        da.raster.bounds,
        foo.raster.bounds,
        decimal=1,
    )
    assert da.shape == (10, 10)
    assert "Checking raster extent versus region bounding box" in caplog.text
    assert "Raster smaller than the region bounding box" not in caplog.text


def test_merge_rasters(
    raster: xr.DataArray,
):
    # Small list of dataarray's
    das = [raster(), raster("baz")]
    # Call the function
    ds = merge_rasters(dataarrays=das)

    # Assert the warning message and output
    assert isinstance(ds, xr.Dataset)


def test__rasterize_chunk():
    # Two overlapping squares, the second one covers 1 cell of the first one
    gdf = gpd.GeoDataFrame(
        {"value": [5.0, 2.0]},
        geometry=[box(0, 0, 2, 2), box(1, 1, 3, 3)],
        crs=4326,
    )

    # Call the function
    out = _rasterize_chunk(
        gdf=gdf,
        column="value",
        bounds=(0.0, 0.0, 10.0, 10.0),
        shape=(10, 10),
        transform=Affine(1, 0, 0, 0, -1, 10),
        dtype=np.float32,
        nodata=0,
        merge_alg=MergeAlg.add,
    )

    # Assert the output
    assert out.shape == (10, 10)
    assert out.dtype == np.float32
    assert (out == 0).sum() == 100 - 7
    assert out.sum() == 5 * 4 + 2 * 4
    assert out[8, 1] == 7  # The overlapping cell


def test__rasterize_chunk_nothing():
    gdf = gpd.GeoDataFrame({"value": [5.0]}, geometry=[box(0, 0, 2, 2)], crs=4326)

    # Call the function with bounds without any geometry
    out = _rasterize_chunk(
        gdf=gdf,
        column="value",
        bounds=(5.0, 5.0, 10.0, 10.0),
        shape=(5, 5),
        transform=Affine(1, 0, 5, 0, -1, 10),
        dtype=np.float32,
        nodata=0,
    )

    # Assert the output
    assert out.shape == (5, 5)
    assert np.all(out == 0)


def test__rasterize_lazy(raster: xr.DataArray):
    da_like = raster().chunk({"y": 5, "x": 4})
    da_like.raster.set_nodata(0)  # Merging by adding requires a zero background
    gdf = gpd.GeoDataFrame(
        {"value": [5.0, 2.0]},
        geometry=[box(0, 0, 2, 2), box(1, 1, 7, 3)],  # The latter crosses chunks
        crs=4326,
    )

    # Call the function
    da = _rasterize_lazy(geom=gdf, column="value", da_like=da_like)

    # Assert the output
    assert da.chunks == da_like.chunks
    assert da.dims == da_like.dims
    assert da.shape == (10, 10)
    assert da.values.sum() == 5 * 4 + 2 * 12
    assert da.values[8, 1] == 7  # The overlapping cell


def test_rasterize(
    exposure_vector_clipped: gpd.GeoDataFrame,
    hazard_clipped: xr.Dataset,
):
    # Call the function
    out = rasterize(
        geom=exposure_vector_clipped,
        column="max_damage_structure",
        ds_like=hazard_clipped,
        all_touched=True,
    )

    # Assert the output
    assert out.raster.shape == hazard_clipped.raster.shape
    assert np.isnan(out.raster.nodata)
    np.testing.assert_almost_equal(np.nansum(out), 3.3000688e07, decimal=0)

    # Replace
    out2 = rasterize(
        geom=exposure_vector_clipped,
        column="max_damage_structure",
        ds_like=hazard_clipped,
        method="replace",
        all_touched=True,
    )

    # Assert the output
    assert out2.raster.shape == hazard_clipped.raster.shape
    assert np.isnan(out2.raster.nodata)
    np.testing.assert_almost_equal(
        np.nansum(out2),
        2.7837082e07,  # Lower ofcourse
        decimal=0,
    )
    assert np.nansum(out2) < np.nansum(out)

    # Default is not touching all cells
    out3 = rasterize(
        geom=exposure_vector_clipped,
        column="max_damage_structure",
        ds_like=hazard_clipped,
    )

    # Assert the output
    assert out3.raster.shape == hazard_clipped.raster.shape
    assert np.nansum(out3) < np.nansum(out)


def test_rasterize_centroid(raster: xr.DataArray):
    da_like = raster()
    # A polygon covering multiple cells, the centroid is in cell (row 7, col 2)
    gdf = gpd.GeoDataFrame(
        {"value": [5.0]},
        geometry=[box(1, 1, 4, 4)],
        crs=4326,
    )

    # Call the function without and with the centroid option
    out = rasterize(geom=gdf, column="value", ds_like=da_like, all_touched=True)
    out_centroid = rasterize(
        geom=gdf,
        column="value",
        ds_like=da_like,
        all_touched=True,
        centroid=True,
    )

    # Assert the output, only the cell containing the centroid is filled
    assert out_centroid.raster.shape == da_like.raster.shape
    assert np.nansum(out_centroid) == 5
    assert np.count_nonzero(~np.isnan(out_centroid)) == 1
    assert out_centroid.values[7, 2] == 5
    assert np.count_nonzero(~np.isnan(out)) > 1


def test_rasterize_centroid_no_mutation(raster: xr.DataArray):
    gdf = gpd.GeoDataFrame(
        {"value": [5.0]},
        geometry=[box(1, 1, 4, 4)],
        crs=4326,
    )
    geom = gdf.geometry.copy()

    # Call the function
    _ = rasterize(geom=gdf, column="value", ds_like=raster(), centroid=True)

    # Assert the input geometries are untouched
    assert gdf.geometry.geom_equals(geom).all()


def test_rasterize_centroid_point(raster: xr.DataArray):
    da_like = raster()
    gdf = gpd.GeoDataFrame(
        {"value": [5.0, 2.0]},
        geometry=gpd.points_from_xy([1.5, 4.5], [1.5, 6.5]),
        crs=4326,
    )

    # Call the function without and with the centroid option
    out = rasterize(geom=gdf, column="value", ds_like=da_like)
    out_centroid = rasterize(geom=gdf, column="value", ds_like=da_like, centroid=True)

    # Assert the output, points are not affected by the centroid option
    np.testing.assert_array_equal(out_centroid.values, out.values)
    assert np.nansum(out_centroid) == 7


@pytest.mark.parametrize("all_touched", [False, True])
def test_rasterize_lazy(
    all_touched: bool,
    exposure_vector_clipped: gpd.GeoDataFrame,
    hazard_clipped: xr.Dataset,
):
    da_like = hazard_clipped[list(hazard_clipped.data_vars)[0]].chunk({"y": 4, "x": 3})

    # Call the function
    out = rasterize(
        geom=exposure_vector_clipped,
        column="max_damage_structure",
        ds_like=da_like,
        all_touched=all_touched,
        lazy=True,
    )

    # Assert the output, should be lazy and the same as the eager result
    assert out.chunks == da_like.chunks
    assert out.raster.shape == da_like.raster.shape
    expected = rasterize(
        geom=exposure_vector_clipped,
        column="max_damage_structure",
        ds_like=da_like,
        all_touched=all_touched,
    )
    np.testing.assert_allclose(out.values, expected.values, rtol=1e-5)


def test_rasterize_errors(exposure_vector_clipped: gpd.GeoDataFrame):
    # Call the function with a nonsense column
    with pytest.raises(
        ValueError, match="'foo' column not found in exposure geometry data"
    ):
        _ = rasterize(
            geom=exposure_vector_clipped,
            column="foo",
            ds_like=None,
        )
