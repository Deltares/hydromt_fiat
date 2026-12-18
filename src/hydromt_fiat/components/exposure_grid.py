"""The exposure grid component."""

import logging
from pathlib import Path
from typing import Any

import pandas as pd
from hydromt.model import Model
from hydromt.model.steps import hydromt_step

from hydromt_fiat import workflows
from hydromt_fiat.components.grid import GridComponent
from hydromt_fiat.errors import MissingRegionError
from hydromt_fiat.gis.raster_utils import check_spatial
from hydromt_fiat.gis.utils import crs_representation
from hydromt_fiat.readers import read_grid
from hydromt_fiat.settings import get_file_from_settings_component
from hydromt_fiat.settings.exposure import (
    ExposureGrid,
    ExposureGridSettings,
    ExposureGridVariable,
)
from hydromt_fiat.utils import (
    CATEGORIZED,
    EXPOSURE,
    EXPOSURE__GRID,
    EXPOSURE__GRID__TYPE,
    EXPOSURE__TYPE,
    GRID,
    OBJECT__TYPE,
    TYPE,
    VALUE,
    VALUES,
    VULNERABILITY,
)
from hydromt_fiat.writers import write_grid

__all__ = ["ExposureGridComponent"]

logger = logging.getLogger(f"hydromt.{__name__}")


class ExposureGridComponent(GridComponent):
    """Exposure grid component.

    Inherits from the HydroMT-core GridComponent model-component.

    Parameters
    ----------
    model : Model
        HydroMT model instance (FIATModel).
    filename : str, optional
        The path to use for reading and writing of component data by default.
        By default "exposure/spatial.nc".
    region_component : str, optional
        The name of the region component to use as reference
        for this component's region. If None, the region will be set to the grid extent.
        Note that the create method only works if the region_component is None.
        For add_data_from_* methods, the other region_component should be
        a reference to another grid component for correct reprojection, by default None.
    """

    _name = EXPOSURE__GRID
    _variable = ExposureGridVariable

    def __init__(
        self,
        model: Model,
        *,
        filename: str = f"{EXPOSURE}/exposure.nc",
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
        """Read the exposure grid data.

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
        if not self.model._assert_model_type(GRID, error=False):
            return
        self.root._assert_read_mode()
        self._initialize()

        # Sort the filename
        # Hierarchy: 1) signature, 2) config file, 3) default
        filename = (
            filename
            or get_file_from_settings_component(self.model.config.data.exposure)
            or self._filename
        )
        # Read the data
        read_path = Path(self.root.path, filename)
        # Return on nothing found
        if not read_path.is_file():
            return
        logger.info("Reading exposure grid data")
        # Read with the simple read function
        ds = read_grid(read_path=read_path, **kwargs)
        # Set the dataset
        self.set(ds)
        # Infer the attributes
        data_attrs = workflows.infer_exposure_grid_attrs(
            ds,
            settings=self.model.config.data.exposure,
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
        """Write the exposure grid data.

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
        if not self.model._assert_model_type(GRID, error=False):
            return
        self.root._assert_write_mode()

        # Check for data. If no data, warn and return
        if len(self.data) == 0:
            logger.info("No exposure grid data found, skip writing.")
            return

        # Get the exposure grid type
        types = set(self._get_attributes(TYPE, spatial=True))
        if (
            not types
            or None in types
            or not all(item in EXPOSURE__GRID__TYPE for item in types)
        ):
            raise ValueError(f"Invalid grid type in data: {types}")

        # Sort out the filename
        # Hierarchy: 1) signature, 2) default
        filename = filename or self._filename
        write_path = Path(self.root.path, filename)

        # Update the config
        self.model.config.data.exposure = ExposureGrid(
            file=write_path,
            settings=ExposureGridSettings(crs=crs_representation(self.data.raster.crs)),
            variables=list(self.data_attrs.values()),
        )
        # Write it in a gdal compliant manner by default
        logger.info("Writing exposure grid data")
        write_grid(
            data=self.data,
            write_path=write_path,
            compress=compress,
            gdal_compliant=gdal_compliant,
            overwrite=self.root.mode.is_override_mode(),
            **kwargs,
        )

    ## Setup methods
    @hydromt_step
    def create(
        self,
        exposure_fname: Path | str,
        vulnerability_name: list[str] | str,
        exposure_link_fname: Path | str | None = None,
        exposure_link: dict[str, Any] | pd.DataFrame | None = None,
        *,
        name: str | None = None,
        expand: bool = True,
        read_kwargs: dict[str, Any] | None = None,
        read_link_kwargs: dict[str, Any] | None = None,
    ) -> None:
        """Create an exposure grid from data sources.

        Parameters
        ----------
        exposure_fname : Path | str
            Path to the exposure data or name of entry in the data catalog.
        vulnerability_name : str, optional
            The name of the vulnerability dataset. The names of the available datasets
            are found in the :py:meth:`~VulnerabilityComponent.data.curves`
            data variables. By default "default".
        exposure_link_fname : Path | str, optional
            Table containing the names of the exposure file and corresponding
            vulnerability curves. By default None.
        exposure_link : dict[str, Any] | pd.DataFrame, optional
            The same type of data provided via `exposure_link_fname`, but
            directly set via a dictionary or a Pandas DataFrame. By default None.
        name : str, optional
            The name of the resulting exposure data in the exposure grid dataset.
            If the name is not provided, it is set to the stem of `exposure_fname`.
            By default None.
        expand : bool, optional
            Whether to expand the exposure grid data to the bounding box of the model
            region. Nothing is done when the exposure data already covers the region.
            By default True.
        read_kwargs : dict, optional
            Optional keyword arguments for reading the `exposure_fname` data. These
            arguments are passed to the HydroMT
            :py:meth:`~hydromt.DataCatalog.get_rasterdataset` method. By default None.
        read_link_kwargs : dict, optional
            Optional keyword arguments for reading the `exposure_link_fname` data.
            These arguments are passed to the HydroMT
            :py:meth:`~hydromt.DataCatalog.get_dataframe` method. By default None.
        """
        self.model._assert_model_type(GRID)
        logger.info("Creating gridded exposure")

        # Check for the vulnerability
        vulnerability = self.model.vulnerability.get_identifiers(vulnerability_name)

        # Region check
        if self.model.region is None:
            raise MissingRegionError("Region is required for setting up exposure grid")

        # Read linking table
        if exposure_link_fname is not None:
            logger.debug(f"Reading exposure link table '{exposure_link_fname}'")
            exposure_link = exposure_link or self.model.data_catalog.get_dataframe(
                exposure_link_fname, **(read_link_kwargs or {})
            )
        # Process the exposure link data
        if exposure_link is not None:
            exposure_link = workflows.process_table(
                table=exposure_link,
                column_name=OBJECT__TYPE,
                index_name=EXPOSURE__TYPE,
            )

        # Read exposure data file from data catalog
        kwargs = {"buffer": 1}
        kwargs.update(read_kwargs or {})
        # Get the data from the catalog
        exposure_data = self.model.data_catalog.get_rasterdataset(
            exposure_fname,
            geom=self.model.region,
            **kwargs,
        )

        # Set the name of the resulting data layer
        name = name or Path(exposure_fname).stem
        logger.info(f"Setting up exposure layer '{name}' from '{exposure_fname}'")
        # Execute the workflow function
        exposure_grid, exposure_attrs = workflows.exposure_grid_default_setup(
            exposure_data=exposure_data,
            vulnerability=vulnerability,
            name=name,
            grid_like=self.like,
            exposure_link=exposure_link,
        )

        # Set the dataset
        self.set(exposure_grid, expand=expand)
        self.set_attrs(name, {**exposure_attrs, VULNERABILITY: vulnerability_name})

    @hydromt_step
    def create_categorized(
        self,
        exposure_fname: Path | str,
        vulnerability_name: str,
        *,
        name: str | None = None,
        expand: bool = True,
        read_kwargs: dict[str, Any] | None = None,
    ) -> None:
        """Create categorized gridded exposure data.

        The data is 'measured' against the available vulnerability curves that match
        the categories in the exposure data.

        Parameters
        ----------
        exposure_fname : Path | str
            The name of (or path to) the exposure data to be setup. The data should
            consist of integer based categories that (idealy) match the entries in the
            vulnerability data.
        vulnerability_name : str, optional
            The name of the vulnerability dataset. The names of the available datasets
            are found in the :py:meth:`~VulnerabilityComponent.data.curves`
            data variables.
        name : str | None, optional
            The name of the variable that the data will have in the dataset.
            If not provided the name is inferred from the stem of `exposure_fname`.
            By default None.
        expand : bool, optional
            Whether to expand the exposure grid data to the bounding box of the model
            region. Nothing is done when the exposure data already covers the region.
            By default True.
        read_kwargs : dict[str, Any] | None, optional
            Optional keyword arguments for reading the `exposure_fname` data.
            These arguments are passed to the HydroMT
            :py:meth:`~hydromt.DataCatalog.get_rasterdataset` method. By default None.
        """
        self.model._assert_model_type(GRID)
        logger.info("Creating gridded value-table based exposure")
        # Check for the vulnerability data
        vulnerability = self.model.vulnerability.get_identifiers(vulnerability_name)
        if self.model.region is None:
            raise MissingRegionError("Region is required for setting up exposure grid")

        # Read the exposure data
        kwargs = {"buffer": 1}
        kwargs.update(read_kwargs or {})
        exposure_data = self.data_catalog.get_rasterdataset(
            exposure_fname,
            geom=self.model.region,
            **kwargs,
        )

        # Execute the workflow function\
        name = name or Path(exposure_fname).stem
        logger.info(f"Setting up categorized layer '{name}' from '{exposure_fname}'")
        exposure_grid = workflows.exposure_grid_categorized_setup(
            exposure_data=exposure_data,
            vulnerability=vulnerability,
            name=name,
            grid_like=self.like,
        )

        # Set the data
        self.set(exposure_grid, expand=expand)
        self.set_attrs(name, {TYPE: CATEGORIZED})

    @hydromt_step
    def create_categorized_values(
        self,
        exposure_name: str,
        vulnerability_name: list[str] | str,
        *,
        exposure_table_fname: Path | str | None = None,
        exposure_table: dict[int, float | int] | None = None,
        columns: list[str] | str | None = None,
        name_prefix: str | None = None,
        index_name: str | None = None,
        default: float | int = 100,
        unit: str = "m**2",
        read_kwargs: dict[str, Any] | None = None,
        select: str | None = None,
    ) -> None:
        """Create linked values to the categorized gridded exposure data.

        This is specific to on of the variables present the exposure data.
        A coordinates and (a) variable(s) are created that link to the values in the
        exposure data variable in terms of values and name.

        The name of the added variables will either be '<exposure_name>_<column>' when
        name_prefix is not provided or '<exposure_name>_<name_prefix>_<column>' when it
        is provided.

        Parameters
        ----------
        exposure_name : str
            The name of the variable in the gridded exposure data to setup the
            values for.
        vulnerability_name : list[str] | str, optional
            The name of the vulnerability dataset(s). The names of the available
            datasets are found in the :py:meth:`~VulnerabilityComponent.data.curves`
            data variables.
        exposure_table_fname : Path | str | None, optional
            Table containing the values of the categories corresponding with the values
            in the exposure data. Multiple columns are accepted and then added to the
            resulting dataset. If not provided, the default value will be used for all
            categories. By default None.
        exposure_table : dict[int, float  |  int] | None, optional
            As an alternative to `exposure_table_fname`, a direct mapping (dictionary)
            of the categories to their values can be provided. The keys will be the
            categories and their values.. the values. By default None.
        columns : list[str] | str, optional
            List of columns to select from the provided table. If not provided,
            all columns from the provided table are used. By Default None.
        name_prefix : str, optional
            Extra naming for the resulting data variables in order to be able to use
            datasets with same columns headers. If not provided, the resulting name of
            the data variable will be the name of the exposure data plus the
            column name. By default None.
        index_name : str, optional
            The name of the index column in the `exposure_table_fname` or
            `exposure_table` data. If not provided, `exposure_name` is used as the
            name of the index column. By default None..
        default : float | int, optional
            The default value when the table is not provided or has missing values
            compared to the categorized exposure data, by default 100.
        unit : str, optional
            The unit (per) of the values, if not the standard (e.g. m**2) the values
            are translated to the standard unit of that category
            (e.g. m**2 for length squared). By default "m**2".
        read_kwargs : dict[str, Any] | None, optional
            Optional keyword arguments for reading the `exposure_table_fname` data.
            These arguments are passed to the HydroMT
            :py:meth:`~hydromt.DataCatalog.get_dataframe` method. By default None.
        select : str, optional
            Query used to select data from the exposure category values
            table. By default None.
        """
        self.model._assert_model_type(GRID)
        logger.info("Creating category values for tabled based exposure grid")
        # Assert the variable is present
        self._assert_entry(exposure_name, spatial=True)

        # Basically a simple check on the vulnerability data
        if not isinstance(vulnerability_name, list):
            vulnerability_name = [vulnerability_name]
        for item in vulnerability_name:
            self.model.vulnerability._assert_entry(item)

        # Get the exposure table from the data catalog, or from input
        if exposure_table_fname is not None:
            logger.debug(f"Reading exposure table '{exposure_table_fname}'")
            exposure_table = exposure_table or self.model.data_catalog.get_dataframe(
                exposure_table_fname,
                **(read_kwargs or {}),
            )

        # Process the input
        if exposure_table is not None:
            exposure_table = workflows.process_table(
                table=exposure_table,
                column_name=VALUE,
                index_name=index_name or exposure_name,
                select=select,
            )

        # Call the workflow function
        exposure_grid_table = workflows.exposure_grid_category_values(
            exposure_data=self.data[exposure_name],
            table=exposure_table,
            unit=unit,
            columns=columns,
            name_prefix=name_prefix,
            index_name=index_name or exposure_name,
            default=default,
        )

        # Set the data
        logger.info(f"Created value layers: {list(exposure_grid_table.data_vars)}")
        self.set(exposure_grid_table)
        for name in exposure_grid_table.data_vars:
            self.set_attrs(name, {TYPE: VALUES, VULNERABILITY: vulnerability_name})

    @hydromt_step
    def create_from_geom(
        self,
        exposure_fname: Path | str,
        vulnerability_name: str,
        column: str,
        curve: str,
        *,
        name: str | None = None,
        method: str = "add",
        centroid: bool = False,
        read_kwargs: dict[str, Any] | None = None,
        select: str | None = None,
    ) -> None:
        """Create exposure grid data from geometry data.

        Parameters
        ----------
        exposure_fname : Path | str
            Path to or entry in the data catalog of the exposure geometry dataset.
        vulnerability_name : str, optional
            The name of the vulnerability dataset. The names of the available datasets
            are found in the :py:meth:`~VulnerabilityComponent.data.curves`
            data variables.
        column : str
            The column from which the value will be burned in.
        curve : str
            The name of the identifier of the curve that is applicable to the
            newly rasterized data.
        name : str | None, optional
            The name of the variable that the data will have in the dataset.
            If not provided the name is inferred from the stem of `exposure_fname`.
            By default None.
        method : str, optional
            The method of which to merge values when rasterizing values into the same
            cell, choose between 'add' and 'replace'. By default 'add'.
        centroid : bool, optional
            Whether to rasterize based purely on the centroids of the geometries,
            this only applies to dataset of which the geometry type is not `point`.
            By default False.
        read_kwargs : dict[str, Any] | None, optional
            Optional keyword arguments for reading the `exposure_fname` data.
            These arguments are passed to the HydroMT
            :py:meth:`~hydromt.DataCatalog.get_geodataframe` method. By default None.
        select : str, optional
            Query used to select data from the exposure geometry data.
            E.g. for 'occupancy_type' one can select 'residential' by providing the
            query "occupancy_type == 'residential'". By default None.
        """
        self.model._assert_model_type(GRID)
        # Check for the vulnerability data
        vulnerability = self.model.vulnerability.get_identifiers(vulnerability_name)

        # Check for the model region
        if self.model.region is None:
            raise MissingRegionError(
                "Region is required for setting up exposure grid",
            )
        if not check_spatial(self.data):
            raise RuntimeError(
                "An existing grid definition is needed for this method \
either use `create_grid` to create purely the grid definition or other create methods"
            )

        logger.info("Creating exposure grid data from exposure geometry data")
        # Get the data from the catalog
        exposure_data = self.data_catalog.get_geodataframe(
            exposure_fname, geom=self.model.region, **(read_kwargs or {})
        )
        # Select values based on a query
        exposure_data = workflows.process_table(
            table=exposure_data,
            transpose=False,
            select=select,
        )

        # Call the workflows function
        exposure_grid, exposure_attrs = workflows.exposure_grid_from_geometries(
            exposure_data=exposure_data,
            column=column,
            curve=curve,
            vulnerability=vulnerability,
            ds_like=self.like,
            method=method,
            centroid=centroid,
        )

        # Set the data
        name = name or Path(exposure_fname).stem
        logger.info(f"Setting exposure layer '{name}' burned in from '{column}'")
        self.set(exposure_grid, name=name)
        self.set_attrs(name, {**exposure_attrs, VULNERABILITY: vulnerability_name})
