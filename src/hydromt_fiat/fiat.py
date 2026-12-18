"""Main module."""

import logging
from pathlib import Path
from typing import Literal

import geopandas as gpd
from hydromt.model import Model
from hydromt.model.components import SpatialModelComponent
from hydromt.model.steps import hydromt_step
from pyproj.crs import CRS

from hydromt_fiat.components import (
    ConfigComponent,
    ExposureGeomsComponent,
    ExposureGridComponent,
    HazardComponent,
    OutputGeomsComponent,
    OutputGridComponent,
    RegionComponent,
    VulnerabilityComponent,
)
from hydromt_fiat.components.config import SETTINGS_DICT
from hydromt_fiat.gis.utils import crs_representation
from hydromt_fiat.utils import (
    CONFIG,
    EXPOSURE,
    GEOMS,
    GRID,
    HAZARD,
    OUTPUT,
    REGION,
    SETTINGS,
    TYPE,
    VULNERABILITY,
)

# Set some global variables
__all__ = ["FIATModel"]
__hydromt_eps__ = ["FIATModel"]  # core entrypoints

# Create a logger
logger = logging.getLogger(f"hydromt.{__name__}")


class FIATModel(Model):
    """Read or write a FIAT model.

    Parameters
    ----------
    root : Path | str, optional
        Model root, by default None.
    config_fname : Path | str, optional
        Name of the configurations file, by default 'settings.toml'.
    type : str, optional
        Set the type of the FIAT model, either 'geom' or 'grid'. By default 'geom'.
    risk : bool, optional
        Whether the model is in risk mode or not. By default False.
    mode : {'r','r+','w'}, optional
        read/append/write mode, by default "w".
    data_libs : list[Path | str] | Path | str, optional
        List of data catalog configuration files, by default None.
    **catalog_keys : dict
        Additional keyword arguments to be passed down to the DataCatalog.
    """

    name: str = "fiat"
    # supported model version should be filled by the plugins
    # e.g. _MODEL_VERSION = ">=1.0, <1.1"
    _MODEL_VERSION = None

    def __init__(
        self,
        root: Path | str | None = None,
        config_fname: Path | str = f"{SETTINGS}.toml",
        *,
        type: str = "geom",
        risk: bool = False,
        mode: str = "r",
        data_libs: list[Path | str] | Path | str | None = None,
        **catalog_keys,
    ):
        super().__init__(
            root,
            components={REGION: RegionComponent(model=self)},
            mode=mode,
            region_component=REGION,
            data_libs=data_libs,
            **catalog_keys,
        )

        ## Setup components
        self.add_component(
            CONFIG,
            ConfigComponent(model=self, filename=config_fname),
        )
        self.add_component(
            f"{EXPOSURE}_{GEOMS}",
            ExposureGeomsComponent(model=self, region_component=REGION),
        )
        self.add_component(
            f"{EXPOSURE}_{GRID}",
            ExposureGridComponent(model=self, region_component=REGION),
        )
        self.add_component(
            HAZARD,
            HazardComponent(model=self, region_component=REGION),
        )
        self.add_component(
            f"{OUTPUT}_{GEOMS}",
            OutputGeomsComponent(model=self),
        )
        self.add_component(
            f"{OUTPUT}_{GRID}",
            OutputGridComponent(model=self),
        )
        self.add_component(
            VULNERABILITY,
            VulnerabilityComponent(model=self),
        )

        # Finish initialization
        self.set_type(self.type or type)
        self.set_risk(risk)

    ## Private methods
    def _assert_model_type(self, type: str, error: bool = True):
        flag = self.type == type
        if error and not flag:
            raise TypeError(
                f"Model is in the wrong type '{self.type}', \
the method requires '{type}'"
            )
        return flag

    ## Properties
    @property
    def config(self) -> ConfigComponent:
        """Access the config component."""
        return self.components[CONFIG]

    @property
    def exposure_geoms(self) -> ExposureGeomsComponent:
        """Access the exposure geoms component."""
        return self.components[f"{EXPOSURE}_{GEOMS}"]

    @property
    def exposure_grid(self) -> ExposureGridComponent:
        """Access the exposure grid component."""
        return self.components[f"{EXPOSURE}_{GRID}"]

    @property
    def hazard(self) -> HazardComponent:
        """Access the hazard component."""
        return self.components[HAZARD]

    @property
    def output_geoms(self) -> OutputGeomsComponent:
        """Access the output geoms component."""
        return self.components[f"{OUTPUT}_{GEOMS}"]

    @property
    def output_grid(self) -> OutputGridComponent:
        """Access the output grid component."""
        return self.components[f"{OUTPUT}_{GRID}"]

    @property
    def risk(self) -> bool:
        """Return the risk mode."""
        return self.config.data.risk

    @property
    def type(self) -> str | None:
        """Return the model type."""
        return self.config.type

    @property
    def vulnerability(self) -> VulnerabilityComponent:
        """Access the vulnerability component."""
        return self.components[VULNERABILITY]

    ## I/O
    @hydromt_step
    def read(self) -> None:
        """Read the FIAT model.

        Does not read model results.
        """
        logger.info("Reading the FIAT model")
        components = [item for item in self.components.values() if item._build]
        for component in components:
            logger.debug(f"Reading the '{component.name_in_model}' component")
            component.read()

    @hydromt_step
    def read_output(self) -> None:
        """Read the FIAT model outputs (results)."""
        logger.info("Reading the FIAT model output")
        components = [item for item in self.components.values() if not item._build]
        for component in components:
            logger.debug(f"Reading the '{component.name_in_model}' component")
            component.read()

    @hydromt_step
    def write(self, **write_kwargs) -> None:
        """Write the FIAT model."""
        logger.info(f"Writing the FIAT model to '{self.root.path.as_posix()}'")
        names = [item.name_in_model for item in self.components.values() if item._build]
        names.remove(CONFIG)
        for name in names:
            logger.debug(f"Writing the '{name}' component")
            self.components[name].write(**(write_kwargs.get(name) or {}))
        logger.debug(f"Writing the '{CONFIG}' component")
        self.config.write(**(write_kwargs.get(CONFIG) or {}))

    ## Mutating methods
    @hydromt_step
    def clear(self) -> None:
        """Clear the model.

        All data from the components are deleted.
        The region is deleted.
        """
        logger.info("Clearing the FIAT model")
        for component in self.components.values():
            component.clear()

    @hydromt_step
    def clip(
        self,
        region: Path | str | gpd.GeoDataFrame,
    ) -> None:
        """Clip the model based on a new (smaller) region.

        All grid-based components are clipped with a buffer of 1 cell.

        Parameters
        ----------
        region : Path | str | gpd.GeoDataFrame
            The region to be used for clipping. It can either be a path to a vector
            file or a geopandas GeoDataFrame.
        """
        # First update the region to the new region, thereby replace
        self.set_region(region, union=False)
        bbox_fstr = [round(float(item), 3) for item in self.region.total_bounds]
        logger.info(
            f"Clipping FIAT model with geometry with bbox {bbox_fstr} "
            f"in crs '{crs_representation(self.region.crs)}'"
        )
        # Call the clip methods of the spatial components
        for name, component in self.components.items():
            if not isinstance(component, SpatialModelComponent) or name == REGION:
                continue
            logger.debug(f"Clipping the '{name}' component")
            component.clip(self.region, inplace=True)

    @hydromt_step
    def move(
        self,
        root: Path,
        write: bool = False,
    ):
        """Move the model to a new directory.

        Could be seen as a model copy,
        when calling :py:meth:`~FIATModel.write` directly afterwards or setting
        write to True.

        Warning
        -------
        Does not directly write the data to the new director when write is set to False.

        Parameters
        ----------
        root : Path
            The path to the new model directory.
        write : bool, optional
            If True, also writes the model to the new directory. By Default False.
        """
        logger.info(f"Moving the FIAT model to '{Path(root).as_posix()}'")
        self.root.set(path=root, mode="w+")
        if write:
            self.write()

    @hydromt_step
    def reproject(
        self,
        crs: CRS | int | str | None = None,
    ) -> None:
        """Reproject the model to a specific coordinate system.

        Parameters
        ----------
        crs : CRS | int | str | None, optional
            The coordinate system to reproject to. If None, the model crs is used, which
            is derived from the region, for reprojecting all spatial components.
            By default None.
        """
        crs = crs or self.crs
        if crs is None:
            raise ValueError(
                "crs was not provided nor found in the model 'crs' attribute"
            )
        if not isinstance(crs, CRS):
            crs = CRS.from_user_input(crs)
        logger.info(f"Reprojecting the model to crs: {crs_representation(crs)}")
        # Call the reproject methods of the spatial components
        for name, component in self.components.items():
            if not isinstance(component, SpatialModelComponent):
                continue
            logger.debug(f"Reprojecting the '{name}' component")
            component.reproject(crs, inplace=True)

    ## Set methods
    @hydromt_step
    def set_config(
        self,
        **settings,
    ) -> None:
        """Set config file entries.

        Parameters
        ----------
        settings : dict
            Settings for the configuration provided as keyword arguments
            (KEY=VALUE).
        """
        logger.info("Setting config entries from user input")
        # Set the other defined settings
        self.config.update(**settings)

    @hydromt_step
    def set_region(
        self,
        region: Path | str | gpd.GeoDataFrame,
        union: bool = False,
    ) -> None:
        """Set the region of the FIAT model.

        Parameters
        ----------
        region : Path | str | gpd.GeoDataFrame
            Path to the region vector file or a loaded vector file that takes the form
            of a geopandas GeoDataFrame.
        union : bool, optional
            If True, a union is created between provided and existing geometries.
            By default False.
        """
        if isinstance(region, (Path, str)):
            region = Path(region)
            logger.info(f"Setting region from '{region.as_posix()}'")
            if not region.is_file():
                raise FileNotFoundError(region.as_posix())
            geom = gpd.read_file(region)
        elif isinstance(region, gpd.GeoDataFrame):
            logger.info("Setting region from the provided geometry data")
            geom = region
        else:
            raise TypeError(
                "Region should either be of type \
`gpd.GeoDataframe` or `Path`/ `str`"
            )
        # Set the region in the region component
        self.components[REGION].set(geom, union=union)

    @hydromt_step
    def set_risk(self, risk: bool) -> None:
        """Set the mode of the model.

        This defines whether the model is in risk mode (True) or in event mode (False).

        When setting to a value different from what it already was, the hazard data
        will be cleared.

        Parameters
        ----------
        risk : bool
            Whether to set the model to risk mode or not.
        """
        if self.risk == risk:
            logger.info(f"Keeping risk mode at {risk}")
            return
        logger.info(f"Set model risk mode to {risk}")
        self.hazard.clear()
        self.config.data.risk = risk

    @hydromt_step
    def set_type(
        self,
        type: Literal["geom", "grid"],
    ) -> None:
        """Set the type of the FIAT model.

        This can be either 'geom' for the geometry model or 'grid' for the raster
        based model.

        Parameters
        ----------
        type : Literal[&quot;geom&quot;, &quot;grid&quot;]
            The type of model.
        """
        if self.type == type:
            logger.debug(f"Model type already set to '{type}'")
            return
        logger.info(f"Setting model type to: '{type}'")
        # Get the model settings minus type and exposure
        settings_dict = self.config.data.to_dict()
        settings_dict.pop(TYPE, None)
        settings_dict.pop(EXPOSURE, None)
        # Create and set new config settings pydantic basemodel
        self.config._data = SETTINGS_DICT[type].model_validate(
            settings_dict,
            context=self.config.context,
        )
