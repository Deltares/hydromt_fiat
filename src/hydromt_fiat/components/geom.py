"""Custom geometry component for HydroMT-FIAT."""

import logging
from abc import abstractmethod
from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import shapely.geometry as sg
from hydromt.model import Model
from hydromt.model.components import SpatialModelComponent
from hydromt.model.steps import hydromt_step
from pydantic import BaseModel
from pyproj.crs import CRS

from hydromt_fiat import workflows
from hydromt_fiat.settings.base import BaseModelF
from hydromt_fiat.utils import NAME

__all__ = ["GeomsComponent"]

logger = logging.getLogger(f"hydromt.{__name__}")


class GeomsComponent(SpatialModelComponent):
    """Base class for FIAT geometry based components."""

    _build = True
    _variable = BaseModel

    def __init__(
        self,
        model: Model,
        *,
        region_component: str | None = None,
    ):
        self._data: dict[str, gpd.GeoDataFrame] | None = None
        self._data_attrs: dict[str, BaseModelF] | None = None
        super().__init__(
            model=model,
            region_component=region_component,
            region_filename=None,
        )

    ## Private methods
    def _assert_entry(self, name: str):
        if name not in self.data or not isinstance(
            self.data[name], (gpd.GeoDataFrame, gpd.GeoSeries)
        ):
            keys = [
                item
                for item in self.data.keys()
                if isinstance(self.data[item], (gpd.GeoDataFrame, gpd.GeoSeries))
            ]
            raise RuntimeError(
                f"Choose from already present geometries: {keys} \
i.e. a GeoDataFrame or run the appropriate `create` method with '{name}' as input"
            )

    def _initialize(self) -> None:
        """Initialize geoms data structure (dict)."""
        if self._data_attrs is None:
            self._data_attrs = {}
        if self._data is None:
            self._data = {}

    ## Properties
    @property
    def _region_data(self) -> gpd.GeoDataFrame | None:
        # Use the total bounds of all geometries as region
        if len(self.data) == 0:
            return None
        bounds = np.column_stack([geom.total_bounds for geom in self.data.values()])
        total_bounds = (
            bounds[0, :].min(),
            bounds[1, :].min(),
            bounds[2, :].max(),
            bounds[3, :].max(),
        )
        region = gpd.GeoDataFrame(geometry=[sg.box(*total_bounds)], crs=self.model.crs)

        return region

    @property
    def data(self) -> dict[str, gpd.GeoDataFrame | gpd.GeoSeries]:
        """Geometries.

        Return dict of `geopandas.GeoDataFrame` or `geopandas.GeoSeries`.
        """
        if self._data is None:
            self._initialize()
        assert self._data is not None
        return self._data

    @property
    def data_attrs(self) -> dict[str, BaseModelF]:
        """Return the data variables/ settings."""
        if self._data_attrs is None:
            self._initialize()
        assert self._data_attrs is not None
        return self._data_attrs

    ## I/O methods
    @abstractmethod
    def read(self):
        """Read method."""
        ...

    @abstractmethod
    def write(self):
        """Write method."""
        ...

    ## Mutating methods
    @hydromt_step
    def clear(self) -> None:
        """Clear the geometry data."""
        logger.debug(f"Clearing the data of {self.__class__.__name__}")
        self._data = None
        self._data_attrs = None
        self._initialize()

    @hydromt_step
    def clip(
        self,
        geom: gpd.GeoDataFrame,
        inplace: bool = False,
    ) -> dict[str, gpd.GeoDataFrame] | None:
        """Clip the vector data.

        Geometry needs to be in the same crs (or lack thereof) as the data.

        Parameters
        ----------
        geom : gpd.GeoDataFrame
            The area to clip the data to.
        inplace : bool, optional
            Whether to do the clipping in place or return a new dictionary containing
            the GeoDataFrames, by default False.

        Returns
        -------
        dict[str, gpd.GeoDataFrame] | None
            Return a dataset if the inplace is False.
        """
        data = {}
        if len(self.data) == 0:
            logger.debug(f"No data in {self.__class__.__name__}, skip clipping")
            return None

        logger.info(f"Clipping data of {self.__class__.__name__}")
        # Loop through all the existing GeoDataFrames and clip them
        for key, gdf in self.data.items():
            if geom.crs and gdf.crs and gdf.crs != geom.crs:
                geom = geom.to_crs(gdf.crs)
            # Based on a spatial index query
            idxs = gdf.sindex.query(
                geom.geometry,
                predicate="contains",
                output_format="dense",
            )
            data[key] = gdf[idxs]
        # If inplace is true, just set the new data and return None
        if inplace:
            self._data = data
            return None
        return data

    @hydromt_step
    def query(
        self,
        geom_name: str,
        query: str,
    ) -> None:
        """Query a geometry dataset to select a subsection of the data.

        Parameters
        ----------
        geom_name : str
            The name of the dataset in the `data` attribute of the component.
        query : str
            The query used on the data to make a selection of the data. For more
            information on how to query the geomerty data, please refer to the
            `pandas eval function page <https://pandas.pydata.org/docs/reference/api/pandas.eval.html#pandas.eval>`_.
            Everything mentioned there is accepted here.
        """
        # Assert the presence of the data
        self._assert_entry(geom_name)

        # Query the data
        logger.info(f"Querying '{geom_name}' with: '{query}'")
        geom_data = self.data[geom_name].query(query).reset_index(drop=True)

        # Set the data
        self.set(geom_data, name=geom_name, replace=False)

    @hydromt_step
    def reproject(
        self,
        crs: CRS | int | str,
        inplace: bool = False,
    ) -> dict[str, gpd.GeoDataFrame] | None:
        """Reproject the vector data.

        Parameters
        ----------
        crs : CRS | int | str
            The coordinate system to reproject to.
        inplace : bool, optional
            Whether to do the reprojection in place or return a new dictionary
            containing the GeoDataFrame's, by default False.

        Returns
        -------
        dict[str, gpd.GeoDataFrame] | None
            Return a dictionary of GeoDataFrame's is inplace is False.
        """
        # If there is no data
        if len(self.data) == 0:
            logger.debug(f"No data in {self.__class__.__name__}, skip reprojecting")
            return None

        logger.info(f"Reproject data in {self.__class__.__name__}")
        # Set the crs
        if not isinstance(crs, CRS):
            crs = CRS.from_user_input(crs)

        data = {}
        # Go through the vector data
        for name, gdf in self.data.items():
            # If no crs, cant reproject
            # If equal, do nothing
            if gdf.crs is None or crs == gdf.crs:
                logger.debug(f"Skip reprojecting '{name}', no crs or crs already equal")
                data[name] = gdf
                continue
            logger.debug(f"Reprojecting '{name}'")
            data[name] = gdf.to_crs(crs)

        # If inplace, just set the data and return nothing
        if inplace:
            self._data = data
            return None
        return data

    @hydromt_step
    def sample(
        self,
        geom_name: str,
        grid_fname: Path | str,
        column_name: str,
        method: str = "point",
        all_touched: bool = True,
        fill_value: float | int = 0,
        select: str | None = None,
        read_kwargs: dict | None = None,
    ) -> None:
        """Sample grid data to geometry data.

        Parameters
        ----------
        geom_name : str,
            Name of the geometry data to add the grid data to. This dataset needs to be
            present in the `data` attribute of the component.
        grid_fname : Path | str
            Name of/ path to the dataset from which to sample the data.
        column_name : str
            Name of the column added to the geodataframe.
        method : str, optional
            The method of sampling the data. If the method is not set to 'point' and the
            geometry data is not of data type point, the method is forwarded to the
            `zonal_stats` method from hydromt. By default 'point'.
        all_touched : bool, optional
            Whether to use all cells touched by the geometry when calculating the zonal
            statistics. This is only applicable when the goemetry data is not point data
            and method is not set 'point'. By default True.
        fill_value : float | int, optional
            The fill value for all entries that were not selected by `select`.
            By default 0.
        select : str, optional
            Query to select for which entries of the geometry data to sample the grid
            data for. By default None.
        read_kwargs : dict, optional
            Optional keyword arguments for reading the `grid_fname` data. These
            arguments are passed to the HydroMT
            :py:meth:`~hydromt.DataCatalog.get_rasterdataset` method. By default None.
        """
        # Assert the presence of the data
        self._assert_entry(geom_name)

        logger.info(f"Sampling '{grid_fname}' to '{geom_name}' as '{column_name}'")
        # Get the data from the catalog
        grid_data = self.data_catalog.get_rasterdataset(
            data_like=grid_fname,
            geom=self.model.region,
            **(read_kwargs or {}),
        )

        # Sample the data
        geom_sampled = workflows.sample_grid_to_geom(
            geom_data=self.data[geom_name],
            grid_data=grid_data,
            column_name=column_name,
            method=method,
            all_touched=all_touched,
            fill_value=fill_value,
            select=select,
        )

        # Set the data
        self.set(geom_sampled, name=geom_name, replace=False)

    def set(
        self,
        data: gpd.GeoDataFrame,
        name: str,
        replace: bool = True,
    ) -> None:
        """Set data in the geoms component.

        Arguments
        ---------
        data : gpd.GeoDataFrame
            New geometry data to add.
        name : str
            Geometry name.
        replace : bool, optional
            Whether the data is meant to replace or not. By default True.
        """
        self._initialize()
        assert self._data is not None
        logger.info(
            f"Adding '{name}' ({len(data)} features) to {self.__class__.__name__}"
        )
        if name in self._data and replace:
            logger.warning(f"Replacing geometry data: {name}")

        if "fid" in data.columns:
            logger.warning(
                f"'fid' column encountered in {name}, \
column will be removed"
            )
            data = data.drop("fid", axis=1)

        # Set the data
        self._data[name] = data

    @hydromt_step
    def set_attrs(
        self,
        name: str,
        attrs: dict[str, Any],
        update: bool = False,
    ) -> None:
        """Set the variable settings for a dataset entry.

        Parameters
        ----------
        name : str
            Name of the dataset entry.
        content : dict
            The content of the variable settings, i.e. the settings themselves.
        update : bool, optional
            Whether to update the data or not. If update is set to False, the
            attributes entry is completely replaced. By default False.
        """
        self._initialize()
        assert self._data_attrs is not None

        # Add name to the content
        attrs[NAME] = name

        logger.debug(f"Setting attributes of '{name}' (update: {update})")
        # Set the data
        if not update or name not in self.data_attrs:
            self.data_attrs[name] = self._variable.model_validate(attrs)
            return
        self.data_attrs[name].update(values=attrs, append=True)
