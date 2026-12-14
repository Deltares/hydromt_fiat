"""The hazard component."""

import logging
from pathlib import Path
from typing import Any

from hydromt.model import Model
from hydromt.model.steps import hydromt_step

from hydromt_fiat import workflows
from hydromt_fiat.components.grid import GridComponent
from hydromt_fiat.errors import MissingRegionError
from hydromt_fiat.gis.utils import crs_representation
from hydromt_fiat.gis.vector import vectorize
from hydromt_fiat.readers import read_grid
from hydromt_fiat.settings import get_file_from_settings_component
from hydromt_fiat.settings.hazard import Hazard, HazardSettings, HazardVariable
from hydromt_fiat.utils import (
    DATA,
    HAZARD,
    RP,
    TYPE,
    VALUE,
)
from hydromt_fiat.writers import write_grid

__all__ = ["HazardComponent"]

logger = logging.getLogger(f"hydromt.{__name__}")


class HazardComponent(GridComponent):
    """Hazard component.

    Inherits from the HydroMT-core GridComponent model-component.

    Parameters
    ----------
    model : Model
        HydroMT model instance (FIATModel).
    filename : str, optional
        The path to use for reading and writing of component data by default.
        By default "hazard.nc".
    region_component : str, optional
        The name of the region component to use as reference
        for this component's region. If None, the region will be set to the grid extent.
        Note that the create method only works if the region_component is None.
        For add_data_from_* methods, the other region_component should be
        a reference to another grid component for correct reprojection, by default None.
    """

    _name = HAZARD
    _variable = HazardVariable

    def __init__(
        self,
        model: Model,
        *,
        filename: str = f"{HAZARD}.nc",
        region_component: str | None = None,
    ):
        self._filename = filename
        super().__init__(
            model,
            region_component=region_component,
        )

    ## I/O methods
    @hydromt_step
    def read(
        self,
        filename: Path | str | None = None,
        **kwargs,
    ) -> None:
        """Read the hazard data.

        Parameters
        ----------
        filename : Path | str, optional
            Filename relative to model root. If None, the value is either taken from
            the model configurations or the `_filename` attribute, by default None.
        **kwargs : dict
            Additional keyword arguments to be passed to the `open_dataset` function
            from xarray.
        """
        # Check the state
        self.root._assert_read_mode()
        self._initialize(skip_read=True)

        # Sort the filename
        # Hierarchy: 1) signature, 2) config file, 3) default
        filename = (
            filename
            or get_file_from_settings_component(self.model.config.data.hazard)
            or self._filename
        )

        # Read the data
        read_path = Path(self.root.path, filename)
        # Return on nothing found
        if not read_path.is_file():
            return
        logger.info("Reading hazard data")
        # Read with the simple read function
        ds = read_grid(read_path=read_path, **kwargs)
        # Set the dataset
        self.set(ds)
        # Infer the attributes
        data_attrs = workflows.infer_hazard_attrs(
            ds,
            settings=self.model.config.data.hazard,
        )
        # Set the attrs
        for name, attrs in data_attrs.items():
            self.set_attrs(name, attrs)

    @hydromt_step
    def write(
        self,
        filename: Path | str | None = None,
        compress: bool = True,
        gdal_compliant: bool = True,
        **kwargs,
    ) -> None:
        """Write the hazard data.

        Parameters
        ----------
        filename : Path | str, optional
            Filename relative to model root. If None, the value is taken from
            the `_filename` attribute, by default None.
        compress : bool, optional
            Whether or not to compress the data, by default True.
        gdal_compliant : bool, optional
            If True, write grid data in a way that is compatible with GDAL,
            by default True.
        **kwargs : dict
            Additional keyword arguments to be passed to the `to_netcdf` method from
            xarray.
        """
        # Check the state
        self.root._assert_write_mode()

        # Check for data. If no data, warn and return
        if len(self.data) == 0:
            logger.info("No hazard data found, skip writing")
            return

        # Sort out the filename
        # Hierarchy: 1) signature, 2) default
        filename = filename or self._filename
        write_path = Path(self.root.path, filename)

        # Update the config
        self.model.config.data.hazard = Hazard(
            file=write_path,
            settings=HazardSettings(crs=crs_representation(self.data.raster.crs)),
            variables=list(self.data_attrs.values()),
        )
        # Write it in a gdal compliant manner by default
        logger.info("Writing hazard data")
        write_grid(
            data=self.data,
            write_path=write_path,
            compress=compress,
            gdal_compliant=gdal_compliant,
            overwrite=self.root.mode.is_override_mode(),
            **kwargs,
        )

    # Setup methods
    @hydromt_step
    def create(
        self,
        hazard_fname: Path | str,
        hazard_type: str,
        unit: str,
        *,
        name: str = DATA,
        return_period: float | int | None = None,
        expand: bool = True,
        region: bool = True,
        fancy: bool = False,
        read_kwargs: dict[str, Any] | None = None,
    ) -> None:
        """Create hazard maps from data sources.

        Parameters
        ----------
        hazard_fname : Path | str
            Path to the hazard file or name of the data catalog entry.
        hazard_type : str, optional
            Type of hazard, e.g. 'water_depth'.
        unit : str, optional
            The unit which the hazard data is in, e.g. 'm' (meters).
        name : str, optional
            The name the hazard layer will have in the data, by default 'data'.
        return_period : float | int, optional
            List of return periods. Length of list should match the number hazard
            files. This entry is required when the model is in risk model
            (`FIATModel.risk`). By default None.
        expand : bool, optional
            Whether to expand the hazard data to the bounding box of the model region.
            Nothing is done when the hazard data already covers the region.
            By default True.
        region : bool, optional
            Whether or not to use the model region. If set to False, a model region is
            created based on the hazard data bounding box or based on the no nodata
            values if `fancy` is set to True. By default True.
        fancy : bool, optional
            Whether to create a region based on the no nodata values of the hazard data.
            By default False.
        read_kwargs : dict, optional
            Optional keyword arguments for reading the `hazard_fname` data. These
            arguments are passed to the HydroMT
            :py:meth:`~hydromt.DataCatalog.get_rasterdataset` method. By default None.

        Returns
        -------
            None
        """
        logger.info("Setting up hazard raster data")
        if self.model.risk and return_period is None:
            raise ValueError("Cannot perform risk analysis without a return period")
        elif not self.model.risk and return_period is not None:
            raise ValueError(
                "Return period is set while the model is not set to risk mode",
            )
        # Quick check on the model region
        if self.model.region is None and region:
            raise MissingRegionError(
                "Model region is missing for setting up hazard data"
            )

        # Read the data
        hazard_data = {}
        kwargs = {"buffer": 1}
        kwargs.update(read_kwargs or {})
        # Loop over the entries
        logger.debug(f"Retrieving '{hazard_fname}' from the data catalog")
        hazard_data = self.model.data_catalog.get_rasterdataset(
            hazard_fname,
            geom=self.model.region,
            **kwargs,
        )

        # Parse hazard files to an xarray dataset
        hazard_grid, hazard_attrs = workflows.hazard_setup(
            hazard_data=hazard_data,
            hazard_type=hazard_type,
            name=name,
            grid_like=self.like,
            return_period=return_period,
            unit=unit,
        )

        # Set the data to the hazard grid component
        logger.info(f"Setting hazard layer '{name}' (expand: {expand})")
        self.set(hazard_grid, expand=expand)
        self.set_attrs(name, hazard_attrs)

        # Set the region if not present and defined by the hazard setup
        if self.model.region is not None:
            logger.info("Model region already set, not derived from hazard data")
            return

        # If no region, set it from the hazard data
        logger.info("Setting the model region from the hazard data")
        region_data = self._region_data if not fancy else vectorize(hazard_grid)
        self.model.set_region(region_data)

        # Clip the data if fancy
        if fancy:
            self.clip(region_data, inplace=True)

    @hydromt_step
    def create_fixed(
        self,
        hazard_name: str,
        hazard_type: str,
        name: str,
        value: float | int,
        *,
        return_period: float | int | None = None,
    ) -> None:
        """Create a fixed value hazard layer.

        This layer will be based on where there are finite values in another layer.

        Parameters
        ----------
        hazard_name : str
            The name of the hazard layer containing the finite values.
        hazard_type : str, optional
            The type of hazard, e.g. "water_depth".
        name : str
            The name of the hazard layer to be created.
        value : float | int
            The fixed value to be set in the new layer.
        return_period : float | int | None, optional
            The return period of the data, needed when the model is set run risk
            calculations. By default None.
        """
        # Assert the existence
        self._assert_entry(hazard_name, spatial=True)

        logger.info(f"Creating fixed hazard layer '{name}' from '{hazard_name}'")
        # Mask the data
        hazard_data = workflows.grid_fixed_from_finite(
            self.data[hazard_name],
            value=value,
        )

        # Set the data
        self.set(hazard_data, name=name)
        self.set_attrs(name, attrs={RP: return_period, TYPE: hazard_type})

    @hydromt_step
    def create_settings_only(
        self,
        hazard_type: str,
        name: str,
        value: float | int,
        *,
        return_period: float | int | None = None,
    ) -> None:
        """Create a hazard layer in settings only.

        This only exists in the settings, there must be no layer in the dataset.

        Parameters
        ----------
        hazard_type : str, optional
            The type of hazard, e.g. "water_depth".
        name : str
            The name of the hazard layer.
        value : float | int
            The constant value of the layer.
        return_period : float | int | None, optional
            The return period of the data, needed when the model is set run risk
            calculations. By default None.
        """
        logger.info(f"Creating settings only hazard layer '{name}'")
        # Directly set in the attributes.
        self.set_attrs(
            name=name,
            attrs={RP: return_period, TYPE: hazard_type, VALUE: value},
        )
