import geopandas as gpd
import numpy as np
import shapely.geometry as sg
import xarray as xr

from hydromt_fiat.workflows import sample_grid_to_geom


def test_sample_grid_to_geom_all_touched(
    sample_grid: xr.DataArray,
):
    # Setup a polygon that does not contain any cell center
    gdf = gpd.GeoDataFrame(geometry=[sg.box(1.6, 7.6, 2.4, 8.4)], crs=4326)

    # Call the function
    out = sample_grid_to_geom(
        geom_data=gdf.copy(),
        grid_data=sample_grid,
        column_name="bar",
        method="mean",
    )
    # Assert the output, all cells touched by the polygon
    np.testing.assert_array_equal(out["bar"].values, [16.5])

    # Call the function without the all touched option
    out = sample_grid_to_geom(
        geom_data=gdf.copy(),
        grid_data=sample_grid,
        column_name="bar",
        method="mean",
        all_touched=False,
    )
    # Assert the output, no cell centers within the polygon
    assert np.isnan(out["bar"].values).all()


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
