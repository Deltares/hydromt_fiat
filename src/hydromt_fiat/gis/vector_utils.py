"""Vector utiliy functions."""

import logging
from itertools import product

import geopandas as gpd
import shapely.geometry as sg
from pyquadkey2 import quadkey

logger = logging.getLogger(f"hydromt.{__name__}")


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


def quadkeys_from_mask(mask: gpd.GeoDataFrame, level: int = 6) -> list[str]:
    """Get quadkyes touched by a mask.

    Parameters
    ----------
    mask : gpd.GeoDataFrame
        The geometry mask.
    level : int, optional
        The quadkey level, by default 6.

    Returns
    -------
    list[str]
        The resulting touched quadkeys.
    """
    # Generate the spatial index if it's not present
    _ = mask.sindex
    # Reproject to wgs84
    mask = mask.to_crs(4326)
    minx, miny, maxx, maxy = mask.total_bounds

    # Get bounding quadkeys
    qtl = quadkey.from_geo((maxy, minx), level=level)
    qbr = quadkey.from_geo((miny, maxx), level=level)

    # Get the tile indices
    txmin = min(qtl.tile[0], qbr.tile[0])
    txmax = max(qtl.tile[0], qbr.tile[0])
    tymin = min(qtl.tile[1], qbr.tile[1])
    tymax = max(qtl.tile[1], qbr.tile[1])

    qks = []
    # Move though all combinations
    for tx, ty in product(range(txmin, txmax + 1), range(tymin, tymax + 1)):
        # Get the quadkey
        qk = quadkey.from_tile((tx, ty), level=level)

        # Get the corners of the quadkey tile
        tl = qk.to_geo(anchor=0)
        br = qk.to_geo(anchor=3)

        # Create a box geometry from it
        tile = sg.box(tl[1], br[0], br[1], tl[0])

        # Get the touched geometries
        found = list(mask.sindex.intersection(tile.bounds))

        # Append if there is an intersection on both the bbox and direct geometry
        if len(found) != 0 and mask.geometry.iloc[found].intersects(tile).any():
            qks.append(str(qk))

    logger.info(f"Found {len(qks)} quadkeys at level {level} touching the mask")
    return qks
