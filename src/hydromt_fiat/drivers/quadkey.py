"""Quadkey vector driver."""

import logging
from pathlib import Path
from typing import ClassVar, Set

import geopandas as gpd
import pandas as pd
from hydromt.data_catalog.drivers import GeoDataFrameDriver
from hydromt.typing import StrPath

from hydromt_fiat.data import CACHE_DIR
from hydromt_fiat.data.cache import cacheit
from hydromt_fiat.gis.vector_utils import quadkeys_from_mask

__all__ = ["QuadkeyVectorDriver"]

QUADKEY_CACHE_DIR = Path(CACHE_DIR, "quadkey")
QUADKEY_CACHE_DIR.mkdir(parents=True, exist_ok=True)

logger = logging.getLogger(f"hydromt.{__name__}")


class QuadkeyVectorDriver(GeoDataFrameDriver):
    """Driver to read anc cache OpenBuildingMap data."""

    name = "quadkey_vector"
    supports_writing = True
    _supported_extensions: ClassVar[Set[str]] = {".gpkg", ".shp", ".geojson", ".fgb"}

    def read(
        self, uris: list[str], mask: gpd.GeoDataFrame | gpd.GeoSeries, **kwargs
    ) -> gpd.GeoDataFrame:
        """Read geometry data based on a mask.

        Parameters
        ----------
        mask : gpd.GeoDataFrame | gpd.GeoSeries
            The mask geometry.

        Returns
        -------
        gpd.GeoDataFrame
            The resulting data.
        """
        # Get the single uri
        uri = uris[0]

        # Get all the quadkeys
        qks = quadkeys_from_mask(mask=mask)
        if len(qks) == 0:
            raise ValueError("Mask did not touch any quadkeys")

        logger.info(f"Retrieving data for {len(qks)} quadkeys from: {uri}")
        logger.debug(f"Quadkeys: {qks}")
        gdfs = []
        # Loop over the quadkeys and download if necessary
        for qk in qks:
            url = uri.format(qk=qk)
            # Call the caching function, download donwload or assert it's already there
            file = cacheit(uri=url, cache_dir=QUADKEY_CACHE_DIR)
            # Append the read data
            gdfs.append(gpd.read_file(file, mask=mask))
        # Make into one geodataframe
        gdf = pd.concat(gdfs, ignore_index=True)
        logger.info(f"Retrieved {len(gdf)} features from {len(qks)} quadkeys")
        # Return the data
        return gdf

    def write(
        self,
        path: StrPath,
        gdf: gpd.GeoDataFrame,
        **kwargs,
    ) -> StrPath:
        """Write OpenBuildingMap data to file.

        Parameters
        ----------
        path : StrPath
            Path to write OBM data to.
        gdf : gpd.GeoDataFrame
            GeoDataFrame containing OBM data.

        Returns
        -------
        StrPath
            Path to the file.
        """
        path = Path(path)
        ext = path.suffix
        if ext not in self._supported_extensions:
            logger.warning(
                f"driver {self.name} has no support for extension {ext}, "
                "switching to .fgb."
            )
            path = path.parent / (path.stem + ".fgb")
        gdf.to_file(path, **kwargs)
        return path
