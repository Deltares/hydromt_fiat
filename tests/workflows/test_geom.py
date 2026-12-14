import geopandas as gpd
import numpy as np
import pytest
import shapely.geometry as sg
import xarray as xr

from hydromt_fiat.workflows import sample_grid_to_geom


def test_sample_grid_to_geom_all_touched(
    sample_grid: xr.DataArray,
    caplog: pytest.LogCaptureFixture,
):
    # Setup polygons that do not contain any cell center
    gdf = gpd.GeoDataFrame(
        geometry=[sg.box(1.6, 7.6, 2.4, 8.4), sg.box(5.6, 3.6, 6.4, 4.4)],
        crs=4326,
    )

    # Call the function
    out = sample_grid_to_geom(
        geom_data=gdf.copy(),
        grid_data=sample_grid,
        column_name="bar",
        method="mean",
    )
    # Assert the output, all cells touched by the polygons
    np.testing.assert_array_equal(out["bar"].values, [16.5, 60.5])

    # Call the function without the all touched option
    out = sample_grid_to_geom(
        geom_data=gdf.copy(),
        grid_data=sample_grid,
        column_name="bar",
        method="mean",
        all_touched=False,
    )
    # Assert the output, no cell centers within the polygon
    assert all(out["bar"].values == 0)
    assert "2 features have no sampled value in 'bar'" in caplog.text


def test_sample_grid_to_geom_centroid(
    sample_grid: xr.DataArray,
):
    # Setup polygon geometries
    gdf = gpd.GeoDataFrame(
        geometry=[sg.box(0.1, 8.1, 1.9, 9.9), sg.box(4.1, 4.1, 5.9, 5.9)],
        crs=4326,
    )

    # Call the function
    out = sample_grid_to_geom(
        geom_data=gdf,
        grid_data=sample_grid,
        column_name="bar",
        method="point",
    )

    # Assert the output, the cells containing the centroids
    np.testing.assert_array_equal(out["bar"].values, [11, 55])


def test_sample_grid_to_geom_distribute(
    sample_grid: xr.DataArray,
):
    # Setup polygon geometries, the first two share the same four cells
    gdf = gpd.GeoDataFrame(
        geometry=[
            sg.box(0.5, 8.5, 1.5, 9.5),
            sg.box(0.0, 8.0, 2.0, 10.0),
            sg.box(4.1, 4.1, 5.9, 5.9),
        ],
        crs=4326,
    )

    # Call the function
    out = sample_grid_to_geom(
        geom_data=gdf,
        grid_data=sample_grid,
        column_name="bar",
        method="distribute",
    )

    # Assert the output, the cell values (sum of 22) are shared based on overlap area
    assert isinstance(out, gpd.GeoDataFrame)
    np.testing.assert_allclose(out["bar"].values, [4.4, 17.6, 198], rtol=1e-2)
    # No values are lost
    np.testing.assert_allclose(out["bar"].values[:2].sum(), 22, rtol=1e-6)


def test_sample_grid_to_geom_distribute_line(
    sample_grid: xr.DataArray,
):
    # Setup line geometries, both have a length of 1 within the cell with value 11
    gdf = gpd.GeoDataFrame(
        geometry=[
            sg.LineString([(0.0, 8.5), (2.0, 8.5)]),
            sg.LineString([(1.0, 8.5), (2.0, 8.5)]),
        ],
        crs=4326,
    )

    # Call the function
    out = sample_grid_to_geom(
        geom_data=gdf,
        grid_data=sample_grid,
        column_name="bar",
        method="distribute",
    )

    # Assert the output, the cell values are shared based on the overlapping length
    np.testing.assert_allclose(out["bar"].values, [15.5, 5.5], rtol=1e-2)


def test_sample_grid_to_geom_distribute_point(
    sample_grid: xr.DataArray,
    caplog: pytest.LogCaptureFixture,
):
    # Setup point geometries, the first two share a cell, the fourth is outside of
    # the grid and the last one is in a nodata cell
    gdf = gpd.GeoDataFrame(
        geometry=[
            sg.Point(1.2, 8.2),
            sg.Point(1.8, 8.8),
            sg.MultiPoint([(2.5, 7.5), (3.5, 7.5)]),
            sg.Point(20.5, 20.5),
            sg.Point(9.5, 0.5),
        ],
        crs=4326,
    )
    # Set the cell of the last point to nodata
    sample_grid[-1, -1] = sample_grid.raster.nodata

    # Call the function
    out = sample_grid_to_geom(
        geom_data=gdf,
        grid_data=sample_grid,
        column_name="bar",
        method="distribute",
    )

    # Assert the output, the cell value (11) is shared by the first two points
    np.testing.assert_array_equal(out["bar"].values, [5.5, 5.5, 45, 0, 0])
    # Only the point outside of the grid is filled, the nodata cell contributes nothing
    assert "1 features have no sampled value in 'bar'" in caplog.text


def test_sample_grid_to_geom_point(
    sample_grid: xr.DataArray,
):
    # Setup point geometries
    gdf = gpd.GeoDataFrame(
        geometry=[sg.Point(0.5, 9.5), sg.Point(1.5, 9.5)],
        crs=4326,
    )

    # Call the function, sampling points requires a dataset
    out = sample_grid_to_geom(
        geom_data=gdf,
        grid_data=sample_grid.to_dataset(),
        column_name="bar",
        method="point",
    )

    # Assert the output
    assert isinstance(out, gpd.GeoDataFrame)
    np.testing.assert_array_equal(out["bar"].values, [0, 1])


def test_sample_grid_to_geom_select(
    sample_grid: xr.DataArray,
):
    # Setup polygon geometries
    gdf = gpd.GeoDataFrame(
        {"type": ["foo", "bar", "foo"]},
        geometry=[
            sg.box(0.1, 8.1, 1.9, 9.9),
            sg.box(2.1, 6.1, 3.9, 7.9),
            sg.box(4.1, 4.1, 5.9, 5.9),
        ],
        crs=4326,
    )

    # Call the function with a selection
    out = sample_grid_to_geom(
        geom_data=gdf.copy(),
        grid_data=sample_grid,
        column_name="bar",
        method="max",
        select="type == 'foo'",
    )
    # Assert the output, only the selected geometries are sampled
    np.testing.assert_array_equal(out["bar"].values, [11, 0, 55])

    # Call the function with a selection and the distribute method
    out = sample_grid_to_geom(
        geom_data=gdf.copy(),
        grid_data=sample_grid,
        column_name="bar",
        method="distribute",
        select="type == 'foo'",
    )
    # Assert the output, only the selected geometries are sampled
    assert out["bar"].values[1] == 0
    np.testing.assert_allclose(out["bar"].values[[0, 2]], [22, 198], rtol=1e-2)


def test_sample_grid_to_geom_zonal_stats(
    sample_grid: xr.DataArray,
):
    # Setup polygon geometries
    gdf = gpd.GeoDataFrame(
        geometry=[sg.box(0.1, 8.1, 1.9, 9.9), sg.box(4.1, 4.1, 5.9, 5.9)],
        crs=4326,
    )

    # Call the function
    out = sample_grid_to_geom(
        geom_data=gdf.copy(),
        grid_data=sample_grid,
        column_name="bar",
        method="max",
    )
    # Assert the output
    np.testing.assert_array_equal(out["bar"].values, [11, 55])

    # Call the function with another statistic
    out = sample_grid_to_geom(
        geom_data=gdf.copy(),
        grid_data=sample_grid,
        column_name="bar",
        method="mean",
    )
    # Assert the output
    np.testing.assert_array_equal(out["bar"].values, [5.5, 49.5])
