import geopandas as gpd
import pytest
import shapely.geometry as sg

from hydromt_fiat.gis.vector_utils import get_geometry_type, quadkeys_from_mask


def test_get_geometry_type():
    # Call the function
    out = get_geometry_type(gpd.GeoDataFrame(geometry=[sg.Point(1, 1)]))
    # Assert the output
    assert out == 0

    # Call the function
    out = get_geometry_type(
        gpd.GeoDataFrame(geometry=[sg.LineString(((1, 1), (2, 2)))])
    )
    # Assert the output
    assert out == 1

    # Call the function
    out = get_geometry_type(gpd.GeoDataFrame(geometry=[sg.box(0, 0, 1, 1)]))
    # Assert the output
    assert out == 2


def test_get_geometry_type_errors():
    gdf = gpd.GeoDataFrame(
        geometry=[sg.GeometryCollection([sg.box(0, 0, 1, 1), sg.box(2, 2, 3, 3)])]
    )
    # Call the function with a non-supported geometry type
    with pytest.raises(
        ValueError,
        match="Unsupported geometry types: {'GeometryCollection'}",
    ):
        _ = get_geometry_type(gdf=gdf)


def test_quadkeys_from_mask():
    mask = gpd.GeoDataFrame(geometry=[sg.box(4.2, 52.0, 4.4, 52.1)], crs=4326)
    # Call the function
    qks = quadkeys_from_mask(mask)
    # Assert the output
    assert qks == ["120202"]


def test_quadkeys_from_mask_level():
    mask = gpd.GeoDataFrame(geometry=[sg.box(4.2, 52.0, 4.4, 52.1)], crs=4326)
    # Call the function with a different level
    qks = quadkeys_from_mask(mask, level=3)
    # Assert the output, shorter quadkey for a bigger tile
    assert qks == ["120"]

    # Call the function with a different level
    qks = quadkeys_from_mask(mask, level=8)
    # Assert the output, multiple smaller tiles touched
    assert qks == ["12020210", "12020211"]


def test_quadkeys_from_mask_crs():
    mask = gpd.GeoDataFrame(geometry=[sg.box(4.2, 52.0, 4.4, 52.1)], crs=4326)
    # Call the function with a mask in a different crs
    qks = quadkeys_from_mask(mask.to_crs(28992))
    # Assert the output, equal to the wgs84 mask
    assert qks == ["120202"]


def test_quadkeys_from_mask_multiple_tiles():
    mask = gpd.GeoDataFrame(geometry=[sg.box(4.2, 52.0, 10.5, 52.1)], crs=4326)
    # Call the function with a mask spanning multiple tiles
    qks = quadkeys_from_mask(mask)
    # Assert the output
    assert qks == ["120202", "120203"]


def test_quadkeys_from_mask_disjoint():
    mask = gpd.GeoDataFrame(
        geometry=[sg.box(4.2, 52.0, 4.4, 52.1), sg.box(10.2, 45.2, 10.4, 45.3)],
        crs=4326,
    )
    # Call the function with two geometries far apart
    qks = quadkeys_from_mask(mask)
    # Assert the output, tiles in between the geometries are not included
    assert qks == ["120202", "120221"]
