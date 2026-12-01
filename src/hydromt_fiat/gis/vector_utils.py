"""Vector utiliy functions."""

import geopandas as gpd
import shapely.geometry as sg


def get_geometry_type(
    gdf: gpd.GeoDataFrame,
):
    """Return the geometry type as an integer."""
    types = set(gdf.geom_type.unique())
    if types <= {sg.Polygon.__name__, sg.MultiPolygon.__name__}:
        return 2
    elif types <= {sg.LineString.__name__, sg.MultiLineString.__name__}:
        return 1
    elif types <= {sg.Point.__name__, sg.MultiPoint.__name__}:
        return 0
    else:
        raise ValueError(f"Unsupported geometry types: {types}")
