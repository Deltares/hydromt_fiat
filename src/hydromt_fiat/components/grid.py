"""Custom grid component for HydroMT-FIAT."""

import logging
from abc import abstractmethod
from typing import Any

import geopandas as gpd
import numpy as np
import shapely.geometry as sg
import xarray as xr
from hydromt.model import Model
from hydromt.model.components import SpatialModelComponent
from hydromt.model.steps import hydromt_step
from pyproj.crs import CRS

from hydromt_fiat.errors import MissingRegionError
from hydromt_fiat.gis.raster import expand_raster_to_bounds
from hydromt_fiat.gis.raster_utils import check_spatial, force_ns
from hydromt_fiat.gis.utils import crs_representation
from hydromt_fiat.settings.variables import GridVariable, Variable
from hydromt_fiat.utils import GRID, NAME

__all__ = ["GridComponent"]

logger = logging.getLogger(f"hydromt.{__name__}")


class GridComponent(SpatialModelComponent):
    """Base class for FIAT grid based components."""

    _build = True
    _name = GRID
    _variable = Variable

    def __init__(
        self,
        model: Model,
        *,
        region_component: str | None = None,
    ):
        self._data: xr.Dataset | None = None
        self._data_attrs: dict[str, GridVariable] | None = None
        super().__init__(
            model=model,
            region_component=region_component,
            region_filename=None,
        )

    ## Private methods
    def _assert_entry(self, name: str, spatial: bool = False):
        keys = [
            item
            for item in self.data.data_vars
            if check_spatial(self.data[item]) == spatial
        ]
        if name not in keys:
            raise RuntimeError(f"Choose from already present data variables: {keys}")

    def _get_attributes(self, attr: str, spatial: bool = False) -> list[Any]:
        """Return attribute from spatial variables."""
        attrs = []
        for var in self.data.data_vars:
            if spatial and not check_spatial(self.data[var]):
                continue
            attrs.append(self.data[var].attrs.get(attr, None))
        return attrs

    def _initialize(self) -> None:
        """Initialize the internal dataset."""
        if self._data_attrs is None:
            self._data_attrs = {}
        if self._data is None:
            self._data = xr.Dataset()

    def _reproject(
        self,
        reproj_fn: str,
        inplace: bool,
        **kwargs,
    ) -> xr.Dataset | None:
        """Reproject data."""
        # Check the spatial component
        if not check_spatial(self.data):
            return None
        # Check for the internal crs
        if self.crs is None:
            return None

        # Reproject the data
        data = []
        attrs = self.data.attrs
        for var in self.data.data_vars:
            if not check_spatial(self.data[var]):
                data.append(self.data[var])
                continue
            da = getattr(self.data[var].raster, reproj_fn)(**kwargs)
            data.append(da)
        # Merge the data back together
        data = xr.merge(data, compat="no_conflicts")
        data.attrs = attrs
        # If inplace, just set the data and return nothing
        if inplace:
            self._data = data
            return None
        return data

    ## Properties
    @property
    def _region_data(self) -> gpd.GeoDataFrame | None:
        """Returns the geometry of the model area of interest."""
        if len(self.data) > 0:
            assert self.bounds is not None
            return gpd.GeoDataFrame(geometry=[sg.box(*self.bounds)], crs=self.crs)
        logger.warning("Region could not be derived from the data.")
        return None

    @property
    def bounds(self) -> tuple[float] | None:
        """Return the bounding box of the data."""
        if len(self.data) > 0:
            return self.data.raster.bounds
        logger.warning("Bounding box could not be derived from the data.")
        return None

    @property
    def crs(self) -> CRS | None:
        """Return the data CRS."""
        if self.data.raster is None or self.data.raster.crs is None:
            logger.warning("CRS of data could not be determined.")
            return None
        return CRS(self.data.raster.crs)

    @property
    def data(self) -> xr.Dataset:
        """Return the data.

        Return
        ------
        xr.Dataset
        """
        if self._data is None:
            self._initialize()
        assert self._data is not None
        return self._data

    @property
    def data_attrs(self) -> dict[str, GridVariable]:
        """Return the data variables/ settings."""
        if self._data_attrs is None:
            self._initialize()
        assert self._data_attrs is not None
        return self._data_attrs

    @property
    def like(self) -> xr.Dataset | None:
        """Return the spatial representation of the data."""
        if check_spatial(self.data):
            return self.data
        return None

    @property
    def res(self) -> tuple[float] | None:
        """Returns the resolution of the model grid."""
        if len(self.data) > 0:
            return self.data.raster.res
        logger.warning("Resolution could not be derived from the data.")
        return None

    @property
    def transform(self) -> tuple[float] | None:
        """Returns spatial transform of the model grid."""
        if len(self.data) > 0:
            return self.data.raster.transform
        logger.warning("Transform could not be derived from the data.")
        return None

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
        """Clear the gridded data."""
        logger.debug(f"Clearing the data of {self.__class__.__name__}")
        self._data = None
        self._data_attrs = None
        self._initialize()

    @hydromt_step
    def clip(
        self,
        geom: gpd.GeoDataFrame,
        buffer: int = 1,
        inplace: bool = False,
    ) -> xr.Dataset | None:
        """Clip the gridded data.

        Parameters
        ----------
        geom : gpd.GeoDataFrame
            The area to clip the data to.
        buffer : int, optional
            A buffer of cells around the clipped area to keep, by default 1.
        inplace : bool, optional
            Whether to do the clipping in place or return a new xr.Dataset,
            by default False.

        Returns
        -------
        xr.Dataset | None
            Return a dataset if the inplace is False.
        """
        # Check the spatial component
        if not check_spatial(self.data):
            logger.debug(f"No spatial data in {self.__class__.__name__}, skip clipping")
            return None

        logger.info(f"Clipping data of {self.__class__.__name__}")
        # If so, clip the data
        data = self.data.raster.clip_geom(
            geom,
            buffer=buffer,
            mask=True,
            all_touched=True,
        )
        # If inplace, just set the data and return nothing
        if inplace:
            self._data = data
            return None
        return data

    @hydromt_step
    def create_grid(
        self,
        res: float | int | None = None,
        ds_like: xr.DataArray | xr.Dataset | None = None,
        crs: CRS | int | str | None = None,
    ) -> None:
        """Create grid coordinates based on model region or another raster.

        Parameters
        ----------
        res : float | int, optional
            The resolution of the grid made from scratch. The grid will created based
            on this resolution and the extent of the model region. By default None.
        ds_like : xr.DataArray | xr.Dataset, optional
            Create coordinates based on another spatial dataset. This argument is
            ignored if `res` is provided, by default None.
        crs : CRS | int | str, optional
            The coordinate system the data is in, by default None.
        """
        # Quick check on whether we can set it up
        if check_spatial(self.data):
            raise RuntimeError(
                f"{self.__class__.__name__} already contains spatial coordinates",
            )
        # Check on the input
        if res is None and ds_like is None:
            raise ValueError("Provide either `res` or `ds_like`")
        # Quick check on the region
        if self.model.region is None and res is not None:
            raise MissingRegionError(
                "Region is required for creating grid dimensions with \
only resolution set"
            )

        # Get the origin
        if res is not None:
            logger.info(f"Creating grid coordinates from the region at res {res}")
            xo, yno, xno, yo = self.model.region.total_bounds
            # Create the coordinates
            ycoords = np.arange(yo - 0.5 * res, yno - 0.5 * res, -res)
            xcoords = np.arange(xo + 0.5 * res, xno + 0.5 * res, res)
        elif ds_like is not None:
            logger.info("Creating grid coordinates from the reference data")
            # Get the coordinates
            ycoords = ds_like[ds_like.raster.y_dim].values
            xcoords = ds_like[ds_like.raster.x_dim].values

        # Assign the coordinates
        self._data = self.data.assign_coords(coords={"y": ycoords, "x": xcoords})
        self.data.raster.set_crs(crs)
        logger.debug(
            f"Grid created with {len(ycoords)} rows and {len(xcoords)} columns"
        )

    @hydromt_step
    def reproject(
        self,
        crs: CRS | int | str,
        inplace: bool = False,
        **kwargs,
    ) -> xr.Dataset | None:
        """Reproject the gridded data.

        Parameters
        ----------
        crs : CRS | int | str
            The coordinate system to reproject to.
        inplace : bool, optional
            Whether to do the reprojection in place or return a new xr.Dataset,
            by default False.
        **kwargs : dict
            Additional keyword arguments to be passed to the `reproject` function
            from hydromt.

        Returns
        -------
        xr.Dataset | None
            Return a dataset if the inplace is False.
        """
        # Check the spatial component
        if not check_spatial(self.data):
            logger.debug(
                f"No spatial data in {self.__class__.__name__}, skip reprojecting",
            )
            return None

        # CRS type ensurance
        if not isinstance(crs, CRS):
            crs = CRS.from_user_input(crs)

        # No need for reprojecting if this is the case
        if crs == self.crs or self.crs is None:
            logger.debug(
                f"Crs of {self.__class__.__name__} already equal or unknown, "
                "skip reprojecting"
            )
            return None

        logger.info(
            f"Reprojecting data in {self.__class__.__name__} "
            f"to {crs_representation(crs)}"
        )
        # Call the internal reproject method
        return self._reproject(
            reproj_fn="reproject",
            inplace=inplace,
            dst_crs=crs,
            **kwargs,
        )

    @hydromt_step
    def reproject_like(
        self,
        ds_like: str | xr.Dataset | xr.DataArray,
        inplace: bool = False,
        **kwargs,
    ) -> xr.Dataset | None:
        """Reproject the gridded data according to another dataset.

        Parameters
        ----------
        ds_like : str | xr.Dataset | xr.DataArray
            The dataset from which the grid definition is taken to reproject the data
            from the component to.
        inplace : bool, optional
            Whether to do the reprojection in place or return a new xr.Dataset,
            by default False.
        **kwargs : dict
            Additional keyword arguments to be passed to the `reproject_like` function
            from hydromt.

        Returns
        -------
        xr.Dataset | None
            Return a dataset if the inplace is False.
        """
        # Check the spatial component
        if not check_spatial(self.data):
            logger.debug(
                f"No spatial data in {self.__class__.__name__}, skip reprojecting",
            )
            return None

        name = "user provided dataset"
        # If it's not a string try to directly reproject
        if not isinstance(ds_like, str):
            logger.info(f"Reprojecting data in {self.__class__.__name__} to {name}")
            # Call the internal reproject method
            return self._reproject(
                reproj_fn="reproject_like",
                inplace=inplace,
                other=ds_like,
                **kwargs,
            )

        # Check whether the component to reproject to is a valid one
        if ds_like not in self.model.components or not isinstance(
            self.model.components[ds_like], GridComponent
        ):
            raise ValueError(f"{ds_like} is not a grid based component")
        # Check if the component to reproject to is the current component
        if ds_like == self._name:
            return

        # Update the name and get the definition of the components grid
        name = f"{ds_like} component"
        ds_like = self.model.components[ds_like].like

        logger.info(f"Reprojecting data in {self.__class__.__name__} to {name}")
        # Call the internal reproject method
        return self._reproject(
            reproj_fn="reproject_like",
            inplace=inplace,
            other=ds_like,
            **kwargs,
        )

    def set(
        self,
        data: xr.Dataset | xr.DataArray,
        name: str | None = None,
        expand: bool = False,
    ) -> None:
        """Set gridded data in the component.

        Parameters
        ----------
        data : xr.Dataset | xr.DataArray
            The data to set.
        name : str | None, optional
            The name of the data when data is of type DataArray and the DataArray
            has not name yet, by default None.
        expand : bool, optional
            Whether to expand the data to the bounding box of the model region.
            Nothing is done when the data already covers the region. By default False.
        """
        # Make sure the grid exists
        self._initialize()
        assert self._data is not None

        # First check the input and typing
        if isinstance(data, xr.DataArray):
            if data.name is None and name is None:
                raise ValueError("DataArray can't be set without a name")
            data.name = name or data.name
            data = data.to_dataset()
        if not isinstance(data, xr.Dataset):
            raise TypeError(f"Wrong input data type: '{data.__class__.__name__}'")

        # Expand if necessary
        if (
            check_spatial(data)
            and self.model.region is not None
            and data.raster.crs is not None
            and expand
        ):
            data = expand_raster_to_bounds(
                ds=data,
                bbox=self.model.region.to_crs(data.raster.crs).total_bounds,
            )
        # Force ns orientation
        data = force_ns(data)
        # Set thet data
        for dvar in data.data_vars:
            logger.info(f"Adding {dvar} to {self.__class__.__name__}")
            if dvar in self._data:
                logger.warning(f"Replacing grid map: '{dvar}'")
            self._data[dvar] = data[dvar]
        self._data.attrs.update(data.attrs)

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
        self.data_attrs[name].update(values=attrs)

    @hydromt_step
    def update_uniform(
        self,
        name: str,
        *,
        mult: float | int = 1,
        add: float | int = 0,
    ) -> None:
        """Update the values of a data uniformly.

        Parameters
        ----------
        name : str
            The name of the data variable.
        mult : float | int, optional
            The multiplication factor, by default 1.
        add : float | int, optional
            The value to add (or substract), by default 0.
        """
        # Assert presence of the variable
        self._assert_entry(name)

        logger.info(f"Updating '{name}' uniformly (mult: {mult}, add: {add})")
        # Update the value
        self.data[name].values = (self.data[name].values * mult) + add
