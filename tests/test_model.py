import logging
from pathlib import Path

import geopandas as gpd
import pandas as pd
import pytest
import xarray as xr
from hydromt.model.mode import ModelMode
from shapely.geometry import MultiPolygon, Polygon

from hydromt_fiat import FIATModel
from hydromt_fiat.components import (
    ConfigComponent,
    ExposureGeomsComponent,
    ExposureGridComponent,
    HazardComponent,
    OutputGeomsComponent,
    OutputGridComponent,
    VulnerabilityComponent,
)
from hydromt_fiat.components.vulnerability import VulnerabilityData
from hydromt_fiat.settings import (
    DEFAULT_GEOM_SETTINGS,
    DEFAULT_GRID_SETTINGS,
    GeomSettings,
)
from hydromt_fiat.utils import (
    CONFIG,
    GEOM,
    GRID,
    REGION,
    SETTINGS,
)


def test_model_empty(tmp_path: Path):
    # Setup an empty fiat model
    model = FIATModel(tmp_path)

    # Assert some basic statements
    assert CONFIG in model.components
    assert REGION in model.components
    assert model.region is None
    assert len(model.components) == 8


def test_model__assert_model_type(tmp_path: Path):
    # Setup an empty fiat model
    model = FIATModel(tmp_path)
    model.set_type(GEOM)

    # Assert it's fine to call
    flag = model._assert_model_type(GEOM)

    # Assert the flag
    assert flag


def test_model__assert_model_type_false(tmp_path: Path):
    # Setup an empty fiat model
    model = FIATModel(tmp_path, type=GRID)

    # Assert it's fine to call
    flag = model._assert_model_type(GEOM, error=False)

    # Assert the flag
    assert not flag


def test_model__assert_model_type_errors(tmp_path: Path):
    # Setup an empty fiat model
    model = FIATModel(tmp_path, type=GRID)

    # Assert it errors
    with pytest.raises(
        TypeError,
        match="Model is in the wrong type",
    ):
        _ = model._assert_model_type(GEOM)


def test_model_basic_geom_read_write(tmp_path: Path):
    # Setup the model
    model = FIATModel(tmp_path, mode="w")

    # Call the necessary setup methods
    model.set_config(risk=True)
    model.set_type(GEOM)
    # Write the model
    model.write()
    model = None
    assert Path(tmp_path, f"{SETTINGS}.toml").is_file()

    # Model in read mode
    model = FIATModel(tmp_path, mode="r")
    model.read()
    model.read_output()

    # Due to flood level
    assert model.config.data != DEFAULT_GEOM_SETTINGS


def test_model_basic_grid_read_write(tmp_path: Path):
    # Setup the model
    model = FIATModel(tmp_path, mode="w")

    # Call the necessary setup methods
    model.set_config(risk=True)
    model.set_type(GRID)
    # Write the model
    model.write()
    model = None
    assert Path(tmp_path, f"{SETTINGS}.toml").is_file()

    # Model in read mode
    model = FIATModel(tmp_path, mode="r")
    model.read()
    model.read_output()

    # Due to flood level
    assert model.config.data != DEFAULT_GRID_SETTINGS


def test_model_clear(  # Dont like this too much, as it is a bit of an integration test
    tmp_path: Path,
    build_region_small: gpd.GeoDataFrame,
    exposure_vector: gpd.GeoDataFrame,
    exposure_grid: xr.Dataset,
    hazard: xr.Dataset,
    vulnerability_curves: pd.DataFrame,
):
    # Setup the model
    model = FIATModel(tmp_path, mode="w", type=GEOM)

    # Set data like a dummy
    model.components[REGION]._data = build_region_small
    model.config._data = GeomSettings()
    model.exposure_geoms._data = {"foo": exposure_vector}
    model.hazard._data = hazard
    model.output_geoms._data = {"foo": exposure_vector}
    model.output_grid._data = exposure_grid
    model.vulnerability._data = VulnerabilityData(vulnerability_curves, pd.DataFrame())
    # Assert the current state
    assert isinstance(model.region, gpd.GeoDataFrame)
    assert model.crs.to_epsg() == 28992
    assert model.config.data.type == GEOM
    assert len(model.exposure_geoms.data) == 1
    assert len(model.exposure_grid.data.data_vars) == 0
    assert len(model.hazard.data.data_vars) == 1
    assert len(model.output_geoms.data) == 1
    assert len(model.output_grid.data.data_vars) == 7
    assert len(model.vulnerability.data.curves) == 1

    # Clear the model
    model.clear()
    # Assert the state afterwards
    assert model.region is None
    assert model.crs is None
    assert model.config.data.type == GEOM
    assert len(model.exposure_geoms.data) == 0
    assert len(model.exposure_grid.data.data_vars) == 0
    assert len(model.hazard.data.data_vars) == 0
    assert len(model.output_geoms.data) == 0
    assert len(model.output_grid.data.data_vars) == 0
    assert len(model.vulnerability.data.curves) == 0


def test_model_clip(  # Dont like this too much, as it is a bit of an integration test
    caplog: pytest.LogCaptureFixture,
    tmp_path: Path,
    build_region: gpd.GeoDataFrame,
    build_region_small: gpd.GeoDataFrame,
    exposure_vector: gpd.GeoDataFrame,
    exposure_grid: xr.Dataset,
    hazard: xr.Dataset,
):
    caplog.set_level(logging.INFO)
    # Setup the model
    model = FIATModel(tmp_path, mode="w")

    # Set data like a dummy
    model.components[REGION]._data = build_region
    model.exposure_geoms._data = {"foo": exposure_vector}
    model.exposure_grid._data = exposure_grid
    model.hazard._data = hazard
    model.output_geoms._data = {"foo": exposure_vector}
    model.output_grid._data = exposure_grid
    # Assert the current state
    assert build_region_small.crs.to_epsg() == 28992
    assert model.exposure_geoms.data["foo"].shape[0] == 543
    assert model.exposure_grid.data.commercial_content.shape == (69, 52)
    assert model.hazard.data.flood_event.shape == (35, 27)
    assert model.output_geoms.data["foo"].shape[0] == 543
    assert model.output_grid.data.commercial_content.shape == (69, 52)

    # Call the clip function
    model.clip(region=build_region_small)
    # Assert the logging, with the bounding box and crs of the new region
    assert "Clipping FIAT model with geometry with bbox [" in caplog.text
    assert "in crs 'EPSG:4326'" in caplog.text
    # Assert the state after
    assert model.region.crs.to_epsg() == 4326
    assert model.exposure_geoms.data["foo"].shape[0] == 12
    assert model.exposure_grid.data.commercial_content.shape == (11, 12)
    assert model.hazard.data.flood_event.shape == (7, 6)
    assert model.output_geoms.data["foo"].shape[0] == 12
    assert model.output_grid.data.commercial_content.shape == (11, 12)


def test_model_move(
    tmp_path: Path,
):
    # Create a model in read mode
    model = FIATModel(tmp_path, mode="r")
    # Assert current properties
    assert model.root.mode == ModelMode.READ
    assert model.root.path == tmp_path

    # Move the root to another directory
    model.move(root=Path(tmp_path, "new_root"))

    # Assert properties and directory
    assert model.root.mode == ModelMode.FORCED_WRITE
    assert model.root.path == Path(tmp_path, "new_root")
    assert Path(tmp_path, "new_root").exists()
    # Assert it's empty
    assert len(list(model.root.path.iterdir())) == 0


def test_model_move_write(
    tmp_path: Path,
):
    # Create a model in read mode
    model = FIATModel(tmp_path, mode="r")
    model.set_type("geom")

    # Move the root to another directory
    model.move(root=Path(tmp_path, "new_root"), write=True)

    # Assert directory
    assert Path(tmp_path, "new_root").exists()
    # Assert it's not empty
    assert len(list(model.root.path.iterdir())) == 1
    assert Path(model.root.path, "settings.toml").is_file()


def test_model_reproject(
    tmp_path: Path,
    build_region: gpd.GeoDataFrame,
    exposure_vector: gpd.GeoDataFrame,
    exposure_grid: xr.Dataset,
    hazard: xr.Dataset,
):
    # Setup the model
    model = FIATModel(tmp_path, "w")

    # Set data like a dummy
    model.components[REGION]._data = build_region
    model.exposure_geoms._data = {"foo": exposure_vector}
    model.exposure_grid._data = exposure_grid
    model.hazard._data = hazard
    model.output_geoms._data = {"foo": exposure_vector}
    model.output_grid._data = exposure_grid
    # Assert the current state
    assert model.crs.to_epsg() == 4326
    assert model.exposure_geoms.data["foo"].crs.to_epsg() == 28992
    assert model.exposure_grid.data.raster.crs.to_epsg() == 28992
    assert model.hazard.data.raster.crs.to_epsg() == 28992
    assert model.output_geoms.data["foo"].crs.to_epsg() == 28992
    assert model.output_grid.data.raster.crs.to_epsg() == 28992
    id_before = id(model.region)

    # Reproject the model, based on the region
    model.reproject()
    # Assert the state
    assert model.crs.to_epsg() == 4326  # Same
    assert model.exposure_geoms.data["foo"].crs.to_epsg() == 4326
    assert model.exposure_grid.data.raster.crs.to_epsg() == 4326
    assert model.hazard.data.raster.crs.to_epsg() == 4326
    assert model.output_geoms.data["foo"].crs.to_epsg() == 4326
    assert model.output_grid.data.raster.crs.to_epsg() == 4326
    assert id_before == id(model.region)  # Nothing happened


def test_model_reproject_sig(
    tmp_path: Path,
    build_region: gpd.GeoDataFrame,
    exposure_vector: gpd.GeoDataFrame,
    exposure_grid: xr.Dataset,
    hazard: xr.Dataset,
):
    # Setup the model
    model = FIATModel(tmp_path, "w")

    # Set data like a dummy
    model.config._data = GeomSettings()
    model._type = GEOM
    model.components[REGION]._data = build_region
    model.exposure_geoms._data = {"foo": exposure_vector}
    model.exposure_grid._data = exposure_grid
    model.hazard._data = hazard
    # Assert the current state
    assert model.crs.to_epsg() == 4326
    assert model.exposure_geoms.data["foo"].crs.to_epsg() == 28992
    assert model.exposure_grid.data.raster.crs.to_epsg() == 28992
    assert model.hazard.data.raster.crs.to_epsg() == 28992
    id_before = id(model.region)

    # Reproject the model, based on the region, output follows geom and grid
    model.reproject(crs="EPSG:3857")
    # Assert the state
    assert model.crs.to_epsg() == 3857
    assert model.exposure_geoms.data["foo"].crs.to_epsg() == 3857
    assert model.exposure_grid.data.raster.crs.to_epsg() == 3857
    assert model.hazard.data.raster.crs.to_epsg() == 3857
    assert id_before != id(model.region)  # It reprojected


def test_model_reproject_errors(
    tmp_path: Path,
):
    # Setup the model
    model = FIATModel(tmp_path, "w")

    # Call the method without specifying a crs and having no region
    with pytest.raises(
        ValueError,
        match="crs was not provided nor found in the model 'crs' attribute",
    ):
        model.reproject()


def test_model_set_config(tmp_path: Path):
    # Setup the model
    model = FIATModel(tmp_path, mode="w")

    # Setup some config variables
    model.set_config(
        risk=True,
        **{"output_dir": "output"},
    )

    # Assert the config component
    assert model.config.data.risk
    assert model.config.data.output_dir == Path("output")


def test_model_set_region(tmp_path: Path, build_region_path: Path):
    # Setup the model
    model = FIATModel(tmp_path, mode="w")
    assert model.region is None

    # Setup the region
    model.set_region(region=build_region_path)
    assert model.region is not None
    assert isinstance(model.region, gpd.GeoDataFrame)
    assert len(model.region) == 1


def test_model_set_region_from_gdf(tmp_path: Path, build_region: gpd.GeoDataFrame):
    # Setup the model
    model = FIATModel(tmp_path, mode="w")
    assert model.region is None

    # Setup the region
    model.set_region(region=build_region)
    assert model.region is not None
    assert isinstance(model.region, gpd.GeoDataFrame)
    assert len(model.region) == 1


def test_model_set_region_union(
    tmp_path: Path,
    box_geometry: gpd.GeoDataFrame,
    build_region: gpd.GeoDataFrame,
):
    # Setup the model
    model = FIATModel(tmp_path, mode="w")
    model.set_region(region=build_region)
    assert isinstance(model.region.geometry[0], Polygon)

    # Replace the region by default
    model.set_region(region=box_geometry)
    assert len(model.region) == 1
    assert isinstance(model.region.geometry[0], Polygon)
    assert model.region.geometry[0].equals(box_geometry.geometry[0])

    # Set the region with a union
    model.set_region(region=build_region, union=True)
    assert len(model.region) == 1
    assert isinstance(model.region.geometry[0], MultiPolygon)


def test_model_set_region_error(tmp_path: Path):
    # Setup the model
    model = FIATModel(tmp_path, mode="w")

    # Setup the region pointing to not a file
    region_no = Path(tmp_path, f"{REGION}.geojson")
    with pytest.raises(FileNotFoundError, match=region_no.as_posix()):
        model.set_region(region=region_no)

    # Setup the region with the wrong type of input
    with pytest.raises(
        TypeError,
        match="Region should either be of type `gpd.GeoDataframe` or `Path`/ `str`",
    ):
        model.set_region(region=2)


def test_model_properties(model_with_region: FIATModel):
    # Setup an empty fiat model
    model = model_with_region

    # Assert the types of model properties
    assert isinstance(model.config, ConfigComponent)
    assert isinstance(model.exposure_geoms, ExposureGeomsComponent)
    assert isinstance(model.exposure_grid, ExposureGridComponent)
    assert isinstance(model.hazard, HazardComponent)
    assert isinstance(model.output_geoms, OutputGeomsComponent)
    assert isinstance(model.output_grid, OutputGridComponent)
    assert isinstance(model.region, gpd.GeoDataFrame)
    assert isinstance(model.vulnerability, VulnerabilityComponent)
