import geopandas as gpd
import pytest
import shapely.geometry as sg

from hydromt_fiat.gis.vector_utils import get_geometry_type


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
