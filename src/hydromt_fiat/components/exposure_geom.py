"""The exposure geometries component."""

import logging
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt
import pandas as pd
from hydromt.model import Model
from hydromt.model.steps import hydromt_step

from hydromt_fiat import workflows
from hydromt_fiat.components.geom import GeomsComponent
from hydromt_fiat.components.utils import expand_path_wildcards
from hydromt_fiat.errors import MissingRegionError
from hydromt_fiat.gis.utils import crs_representation
from hydromt_fiat.readers import read_geoms
from hydromt_fiat.settings.exposure import (
    ExposureGeometry,
    ExposureGeometrySettings,
    ExposureGeometryVariable,
)
from hydromt_fiat.settings.utils import get_config_list_files
from hydromt_fiat.utils import (
    COST__TYPE,
    EXPOSURE,
    GEOM,
    IMPACT__TYPE,
    OBJECT__TYPE,
    VALUE,
    VULNERABILITY,
)
from hydromt_fiat.writers import write_geoms

__all__ = ["ExposureGeomsComponent"]

logger = logging.getLogger(f"hydromt.{__name__}")


class ExposureGeomsComponent(GeomsComponent):
    """Exposure geometries component.

    Parameters
    ----------
    model : Model
        HydroMT model instance (FIATModel).
    filename : Path | str, optional
        The path to use for reading and writing of component data by default.
        By default "exposure/{name}.fgb".
    region_component : str, optional
        The name of the region component to use as reference for this component's
        region. If None, the region will be set to the union of all geometries in
        the data dictionary. By default None.
    """

    _variable = ExposureGeometryVariable

    def __init__(
        self,
        model: Model,
        *,
        filename: Path | str = f"{EXPOSURE}/{{name}}.fgb",
        region_component: str | None = None,
    ):
        self._filename: Path | str = filename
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
        r"""Read exposure geometry files.

        Key-word arguments are passed to :py:func:`geopandas.read_file`.

        Parameters
        ----------
        filename : Path | str, optional
            Filename relative to model root. Should contain a {name} placeholder
            which will be used to determine the names/keys of the geometries.
            If None, the value(s) is/ are either taken from the model configurations or
            the `_filename` attribute, by default None.
        **kwargs : dict
            Additional keyword arguments that are passed to the
            `geopandas.read_file` function.
        """
        if not self.model._assert_model_type(GEOM, error=False):
            logger.info("Model type not set to 'geom', skipping reading")
            return
        self.root._assert_read_mode()
        self._initialize(skip_read=True)

        # Sort the filenames
        # Hierarchy: 1) signature, 2) settings file, 3) default
        files = (
            expand_path_wildcards(self.root.path, filename=filename)
            or get_config_list_files(self.model.config.data.exposure)
            or expand_path_wildcards(self.root.path, filename=self._filename)
        )
        assert files is not None  # Yh..
        # Loop through the found files
        logger.info("Reading exposure geometry data")
        for read_path in files:
            if not read_path.is_file():
                continue
            name = read_path.stem
            logger.info(f"Reading '{name}' exposure geometry")
            # Read the data
            data = read_geoms(read_path=read_path, **kwargs)
            # Set the data
            self.set(data=data, name=name)
            # Infer attibutes and set those
            self.set_attrs(
                name,
                workflows.infer_exposure_geom_attrs(
                    name,
                    self.model.config.data.exposure,
                ),
            )

    @hydromt_step
    def write(
        self,
        filename: Path | str | None = None,
        drop_intermediates: bool = True,
        **kwargs,
    ) -> None:
        """Write exposure geometries to a vector file.

        Key-word arguments are passed to :py:meth:`geopandas.GeoDataFrame.to_file`.

        Parameters
        ----------
        filename : Path | str, optional
            Filename relative to model root. Should contain a {name} placeholder
            which will be used to determine the names/keys of the geometries.
            If None, the value(s) is/ are derived from the `_filename` attribute,
            by default None.
        drop_intermediates : bool, optional
            Whether or not to drop the columns created for internal use in HydroMT-FIAT
            when writing. By default True.
        **kwargs : dict
            Additional keyword arguments that are passed to the
            `geopandas.to_file` function.
        """
        if not self.model._assert_model_type(GEOM, error=False):
            logger.info("Model type not set to 'geom', skipping writing")
            return
        self.root._assert_write_mode()

        # If no data to write, return
        if len(self.data) == 0:
            logger.info("No geoms data found, skip writing.")
            return

        # Sort the filename
        # Hierarchy: 1) Signature, 2) default
        filename = filename or self._filename
        filename = Path(filename).as_posix()

        # The entries for the config
        cfg = []

        # Loop through the datasets
        logger.info("Writing exposure geometry data")
        for name, gdf in self.data.items():
            if len(gdf) == 0:
                logger.warning(f"{name} is empty. Skipping...")
                continue

            # Create the outgoing file path
            write_path = Path(self.root.path, filename.format(name=name))
            entry = ExposureGeometry(file=write_path, variables=self.data_attrs[name])
            # Due to header overloading, this is not solved properly in
            # the config component
            if gdf.crs is not None:
                entry.settings = ExposureGeometrySettings(
                    crs=crs_representation(gdf.crs)
                )
            logger.info(
                f"Writing '{name}' exposure geometry",
            )
            # Write the entire thing to vector file
            if drop_intermediates:
                gdf = gdf.drop([COST__TYPE, OBJECT__TYPE], axis=1, errors="ignore")
            write_geoms(
                data=gdf,
                write_path=write_path,
                **kwargs,
            )
            cfg.append(entry)

        # Set the config entries
        self.model.config.data.exposure = cfg

    ## Setup methods
    @hydromt_step
    def create(
        self,
        exposure_fname: Path | str,
        exposure_link_fname: Path | str | None = None,
        exposure_object_type_column: str | None = None,
        exposure_object_type_fill: str | None = None,
        *,
        name: str | None = None,
        redo: bool = False,
        strip: bool = False,
        keep: list[str] | None = None,
        predicate: str = "contains",
        read_kwargs: dict[str, Any] | None = None,
        read_link_kwargs: dict[str, Any] | None = None,
    ) -> None:
        """Create/ prepare the exposure from a data source.

        Parameters
        ----------
        exposure_fname : Path | str
            The name of/ path to the raw exposure dataset.
        exposure_link_fname : Path | str, optional
            The name of/ path to the dataset containing the mapping of the exposure
            types to the vulnerability data, by default None.
        exposure_object_type_column : str, optional
            The name of column in the raw dataset that specifies the object type,
            e.g. the occupancy type. If not provided, the first string value (text)
            column (if not present, first columns in general) is presumed to be the
            column containing the object type. By default None.
        exposure_object_type_fill : str, optional
            Value to which missing entries in the exposure object type column will be
            mapped to, if provided. By default None.
        name : str, optional
            The name of the dataset to be created. If None, the name is derived from
            the stem of the `exposure_fname` argument. By default None.
        redo : bool, optional
            If True, the exposure data is taken from the internal data of the component
            in order to re-prepare it for the next steps. By default False.
        strip : bool, optional
            If True, all columns except for the object type column and the geometry
            column are stripped away. By default False.
        keep : list[str], optional
            List of column names to keep in addition to the object type column and
            the geometry column. By default None.
        predicate : str, optional
            Method on how to select the data that falls within the region geometry.
            For more information see `geopandas.sjoin`. By default 'contains'.
        read_kwargs : dict, optional
            Optional keyword arguments for reading the `exposure_fname` data.
            These arguments are passed to the HydroMT
            :py:meth:`~hydromt.DataCatalog.get_geodataframe` method. By default None.
        read_link_kwargs : dict, optional
            Optional keyword arguments for reading the `exposure_link_fname` data.
            These arguments are passed to the HydroMT
            :py:meth:`~hydromt.DataCatalog.get_dataframe` method. By default None.
        """
        self.model._assert_model_type(GEOM)
        logger.info("Setting up exposure geometries")
        # Check for region
        if self.model.region is None and not redo:
            # TODO Replace with custom error class
            raise MissingRegionError(
                "Region is None -> \
use 'set_region' before this method"
            )

        # Get the name based on the stem of a path
        name = name or Path(exposure_fname).stem

        # Check if we want to re-setup the exposure data and internal link
        if redo:
            logger.info(f"Redoing the setup of '{exposure_fname}'")
            self._assert_entry(exposure_fname)
            exposure_fname = self.data[exposure_fname]

        # Get ze data
        kwargs = {"predicate": predicate}
        kwargs.update(**read_kwargs or {})
        exposure_data = self.model.data_catalog.get_geodataframe(
            data_like=exposure_fname,
            geom=(self.model.region if not redo else None),
            **kwargs,
        )
        logger.info(f"Read {len(exposure_data)} exposure features for '{name}'")
        exposure_link = None
        if exposure_link_fname is not None:
            exposure_link = self.model.data_catalog.get_dataframe(
                data_like=exposure_link_fname,
                **(read_link_kwargs or {}),
            )
        else:
            logger.debug("No exposure link data provided")

        # Call the workflows function(s) to manipulate the data
        exposure_vector = workflows.exposure_geoms_setup(
            exposure_data=exposure_data,
            exposure_link=exposure_link,
            exposure_object_type_column=exposure_object_type_column,
            exposure_object_type_fill=exposure_object_type_fill,
            strip=strip,
            keep=keep,
        )
        # Set the data directly
        self.set(exposure_vector, name=name)

    @hydromt_step
    def create_link(
        self,
        exposure_name: str,
        impact_type: str | list[str],
        vulnerability_name: str,
    ) -> None:
        """Link the exposure geometry data to the vulnerability data.

        Will link with the vulnerability data to set a curve for each
        exposure type.

        Warning
        -------
        Run :py:meth:`~VulnerabilityComponent.setup` beforehand
        (see vulnerability component).

        Parameters
        ----------
        exposure_name : str
            The name of the exposure dataset. If exposure_data is None, this name
            should be present in the `data` attribute of the component.
        impact_type : str | list[str], optional
            The type of impact to link to the exposure data, which should be present
            in the vulnerability identifiers table. Can either be a single string or
            a list of strings.
        vulnerability_name : str, optional
            The name of the vulnerability dataset. The names of the available datasets
            are found in the :py:meth:`~VulnerabilityComponent.data.curves`
            data variables.
        """
        # Check for data
        self.model._assert_model_type(GEOM)
        self._assert_entry(exposure_name)
        logger.info(
            f"Linking '{exposure_name}' to vulnerability '{vulnerability_name}' "
            f"for impact type(s): {impact_type}"
        )
        exposure_data = self.data[exposure_name]

        # Check for vulnerability
        vulnerability = self.model.vulnerability.get_identifiers(vulnerability_name)

        # Call the workflow function to link the data
        exposure_vector = workflows.exposure_geoms_link_vulnerability(
            exposure_data=exposure_data,
            vulnerability=vulnerability,
            impact_type=impact_type,
        )

        # Set the data in the component
        self.set(exposure_vector, name=exposure_name, replace=False)
        self.set_attrs(
            exposure_name,
            {IMPACT__TYPE: impact_type, VULNERABILITY: vulnerability_name},
            update=True,
        )

    @hydromt_step
    def create_max_value(
        self,
        exposure_name: str,
        impact_type: str,
        vulnerability_name: str,
        *,
        exposure_cost_table_fname: Path | str | None = None,
        exposure_cost_table: dict[str, Any] | pd.DataFrame | None = None,
        exposure_cost_link_fname: Path | str | None = None,
        per_unit: bool = True,
        read_table_kwargs: dict[str, Any] | None = None,
        read_link_kwargs: dict[str, Any] | None = None,
        select: str | None = None,
    ) -> None:
        """Create the maximum potential value per object in an existing dataset.

        This can be either monetary or something else. It just represents the
        maximum value that can be 'lost' per object.

        Warning
        -------
        Run `vulnerability.create` beforehand (see vulnerability component).

        Parameters
        ----------
        exposure_name : str
            The name of the existing dataset.
        impact_type : str
            Type of impact corresponding with the vulnerability data, e.g. 'damage'.
        vulnerability_name : str, optional
            The name of the vulnerability dataset. The names of the available datasets
            are found in the :py:meth:`~VulnerabilityComponent.data.curves`
            data variables.
        exposure_cost_table_fname : Path | str
            The name of/ path to the mapping of the costs per subtype of the
            exposure type, e.g. 'residential_structure' or 'residential_content'.
        exposure_cost_table : dict[str, Any] | pd.DataFrame, optional
            The same type of data provided via `exposure_cost_table_fname`, but
            directly set via a dictionary or a Pandas DataFrame. By default None.
        exposure_cost_link_fname : Path | str, optional
            A linking table to like the present object type with the identifiers
            defined in the cost table. If None, it is assumed the present object type
            matches the identifiers in the cost table. By default None.
        per_unit : str, optional
            Whether or not the value provided in the cost table are per unit length or
            per unit area. Therefore, if True, the values are multiplied by either
            the length or area of the features. By default True.
        read_table_kwargs : dict, optional
            Optional keyword arguments for reading the `exposure_cost_table_fname` data.
            These arguments are passed to the HydroMT
            :py:meth:`~hydromt.DataCatalog.get_dataframe` method. By default None.
        read_link_kwargs : dict, optional
            Optional keyword arguments for reading the `exposure_cost_link_fname` data.
            These arguments are passed to the HydroMT
            :py:meth:`~hydromt.DataCatalog.get_dataframe` method. By default None.
        select : str, optional
            Keyword arguments used to select data from the exposure cost table.
            E.g. a column is present named 'country' and the wanted values are in the
            row with 'UK', provided "country == 'UK'" as a query. By default None.
        """
        self.model._assert_model_type(GEOM)
        logger.info(f"Setting up maximum value for {exposure_name}")
        # Some checks on the input
        self._assert_entry(exposure_name)

        # First get the vulnerability data
        vulnerability = self.model.vulnerability.get_identifiers(vulnerability_name)

        # Get the exposure costs table from the data catalog
        if exposure_cost_table_fname is not None:
            exposure_cost_table = (
                exposure_cost_table
                or self.model.data_catalog.get_dataframe(
                    exposure_cost_table_fname,
                    **(read_table_kwargs or {}),
                )
            )
        if exposure_cost_table is None:
            raise ValueError(
                "'exposure_cost_table' is required. \
Either provide a filename or a dictionary/ DataFrame."
            )
        exposure_cost_table = workflows.process_table(
            table=exposure_cost_table,
            column_name=VALUE,
            index_name=COST__TYPE,
            select=select,
        )
        logger.debug(f"Using {len(exposure_cost_table)} cost types from the cost table")

        # Get the exposure cost link is not None
        exposure_cost_link = None
        if exposure_cost_link_fname is not None:
            exposure_cost_link = self.model.data_catalog.get_dataframe(
                exposure_cost_link_fname,
                **(read_link_kwargs or {}),
            )

        # Call the workflows function to add the max damage
        exposure_vector = workflows.max_value(
            self.data[exposure_name],
            exposure_cost_table=exposure_cost_table,
            impact_type=impact_type,
            vulnerability=vulnerability,
            exposure_cost_link=exposure_cost_link,
            per_unit=per_unit,
        )

        # Set the data back, its a bit symbolic as the dataframe is mutable...
        self.set(exposure_vector, exposure_name, replace=False)

    def create_max_value_direct(
        self,
        exposure_name: str,
        value: float | int | np.ndarray | pd.DataFrame,
        impact_type: str,
        impact_subtype: str | None = None,
        per_unit: bool = True,
    ) -> None:
        """Create the maximum potential value directly from a provided value.

        The new column name will be 'max_<impact_type>_<impact_subtupe>'.

        Parameters
        ----------
        exposure_name : str
            The name of the existing dataset.
        values : float | int | np.ndarray | pd.DataFrame
            The value, either total or per unit area or length.
        impact_type : str
            Type of impact corresponding with the vulnerability data, e.g. 'damage'.
        impact_subtype : str | None, optional
            The subtype of the impact type. This value can defined to separate
            individual components. By default None.
        per_unit : bool, optional
            Whether 'value' is per unit area or length, by default True.
        """
        self.model._assert_model_type(GEOM)
        logger.info(f"Setting up maximum value from direct values for {exposure_name}")
        # Some checks on the input
        self._assert_entry(exposure_name)
        # Call the workflows function to add the max damage
        exposure_vector = workflows.max_value_direct(
            self.data[exposure_name],
            value=value,
            impact_type=impact_type,
            impact_subtype=impact_subtype,
            per_unit=per_unit,
        )

        # Set the data back,
        # Again... its a bit symbolic as the dataframe is mutable...
        self.set(exposure_vector, exposure_name, replace=False)

    @hydromt_step
    def update_column(
        self,
        exposure_name: str,
        columns: list[str],
        values: int
        | float
        | str
        | list[int | float | str]
        | npt.NDArray[np.int64 | np.float64 | np.str_],
    ) -> None:
        """Update an existing dataset by adding columns with values.

        Parameters
        ----------
        exposure_name : str
            The name of the existing dataset.
        columns : list[str]
            A list of the names of the columns.
        values : int | float | str | list | np.ndarray
            The correspoding values of the columns. Either a single value set for
            all columns, a list of values corresponding to the number of columns or
            a 2d array.
        """
        self.model._assert_model_type(GEOM)
        logger.info(f"Updating exposure data with {columns} columns")
        # Some checks on the input
        self._assert_entry(exposure_name)

        # Call the workflow function
        exposure_vector = workflows.exposure_geoms_add_columns(
            self.data[exposure_name], columns=columns, values=values
        )

        # Symbolically set back the data
        self.set(exposure_vector, name=exposure_name, replace=False)
