from pathlib import Path

import pytest

from hydromt_fiat import FIATModel
from hydromt_fiat.utils import (
    CURVES,
    DAMAGE,
    EXPOSURE,
    FLOOD_LEVEL,
    FN,
    FN__CURVE,
    GEOM,
    GRID,
    HAZARD,
    MAX,
    REGION,
    SETTINGS,
    WATER__DEPTH,
)


@pytest.mark.integration
def test_build_model_geom(
    tmp_path: Path,
    build_data_catalog_path: Path,
    global_data_catalog_path: Path,
    build_region_small: Path,
):
    ## HydroMT-FIAT
    # Setup the model
    model = FIATModel(
        root=tmp_path,
        mode="w+",
        data_libs=[build_data_catalog_path, global_data_catalog_path],
    )

    # Add model type and region
    model.set_config(modeltype=GEOM)
    model.set_region(build_region_small)
    model.set_type(GEOM)

    # Setup the vulnerability
    model.vulnerability.create(
        vulnerability_fname="jrc_curves",
        unit="m",
        method=FLOOD_LEVEL,
        hazard_type="water_level",
        vulnerability_link_fname="jrc_curves_link",
        select="continent == 'europe'",
    )

    # Add an hazard layer
    model.hazard.create(
        hazard_fname="flood_event",
        hazard_type="water_depth",
        unit="m",
        name="flood_event",
    )

    # Setup the exposure geometry data
    model.exposure_geoms.create(
        exposure_fname="buildings",
        exposure_object_type_column="gebruiksdoel",
        exposure_link_fname="buildings_link",
        exposure_object_type_fill="unknown",
    )
    model.exposure_geoms.create_link(
        exposure_name="buildings",
        impact_type=DAMAGE,
        vulnerability_name="jrc_curves",
    )
    model.exposure_geoms.create_max_value(
        exposure_name="buildings",
        impact_type=DAMAGE,
        vulnerability_name="jrc_curves",
        exposure_cost_table_fname="jrc_damage",
        select="country == 'Netherlands'",  # Select the correct row from the data
    )
    # Needed for flood calculations
    model.exposure_geoms.update_column(
        exposure_name="buildings",
        columns=["ref", "method"],
        values=[0, "centroid"],
    )

    # Assert the state
    assert model.region is not None  # Can't build otherwise but still
    assert model.config.data.type == GEOM
    assert len(model.vulnerability.data.curves.jrc_curves) == 1001
    assert "rs1" in model.vulnerability.data.curves.curve_jrc_curves
    assert "flood_event" in model.hazard.data.data_vars
    assert model.hazard.data["flood_event"].shape == (7, 6)
    assert model.vulnerability.data_attrs["jrc_curves"].method == FLOOD_LEVEL
    assert model.hazard.data_attrs["flood_event"].type == WATER__DEPTH
    assert "buildings" in model.exposure_geoms.data  # Kind of obvious
    assert len(model.exposure_geoms.data["buildings"]) == 12
    assert f"{FN}_{DAMAGE}_structure" in model.exposure_geoms.data["buildings"].columns
    assert f"{MAX}_{DAMAGE}_structure" in model.exposure_geoms.data["buildings"].columns

    # Write the model
    model.write()

    # Assert the written output (paths)
    assert Path(tmp_path, f"{REGION}.geojson").is_file()
    assert Path(tmp_path, f"{SETTINGS}.toml").is_file()
    assert Path(tmp_path, f"{CURVES}.nc").is_file()
    assert Path(tmp_path, f"{HAZARD}.nc").is_file()
    assert Path(tmp_path, EXPOSURE, "buildings.fgb").is_file()


@pytest.mark.integration
def test_build_model_grid(
    tmp_path: Path,
    build_data_catalog_path: Path,
    global_data_catalog_path: Path,
    build_region_small: Path,
):
    ## HydroMT-FIAT
    # Setup the model
    model = FIATModel(
        root=tmp_path,
        mode="w+",
        data_libs=[build_data_catalog_path, global_data_catalog_path],
    )

    # Add model type and region
    model.set_config(modeltype=GRID)
    model.set_region(build_region_small)
    model.set_type(GRID)

    # Setup the vulnerability
    model.vulnerability.create(
        vulnerability_fname="jrc_curves",
        unit="m",
        method=FLOOD_LEVEL,
        hazard_type="water_level",
        vulnerability_link_fname="jrc_curves_link",
        select="continent == 'europe'",
    )

    # Add an hazard layer
    model.hazard.create(
        hazard_fname="flood_event",
        hazard_type="water_depth",
        unit="m",
        name="flood_event",
    )

    # Setup the exposure grid data
    model.exposure_grid.create(
        exposure_fname="commercial_structure",
        vulnerability_name="jrc_curves",
        exposure_link_fname="exposure_grid_link",
        name="commercial_structure",
    )
    model.exposure_grid.create(
        exposure_fname="commercial_content",
        vulnerability_name="jrc_curves",
        exposure_link_fname="exposure_grid_link",
        name="commercial_content",
    )

    # Assert the state
    assert model.region is not None  # Can't build otherwise but still
    assert model.config.data.type == GRID
    assert len(model.vulnerability.data.curves.jrc_curves) == 1001
    assert "rs1" in model.vulnerability.data.curves.curve_jrc_curves
    assert "flood_event" in model.hazard.data.data_vars
    assert model.hazard.data["flood_event"].shape == (7, 6)
    assert len(model.exposure_grid.data.data_vars) == 2
    assert "commercial_content" in model.exposure_grid.data.data_vars
    assert model.exposure_grid.data["commercial_content"].attrs[FN__CURVE] == "cm1"
    assert model.vulnerability.data_attrs["jrc_curves"].method == FLOOD_LEVEL
    assert model.hazard.data_attrs["flood_event"].type == WATER__DEPTH
    assert model.exposure_grid.data_attrs["commercial_content"].fn_curve == "cm1"

    # Write the model
    model.write()

    # Assert the written output (paths)
    assert Path(tmp_path, f"{REGION}.geojson").is_file()
    assert Path(tmp_path, f"{SETTINGS}.toml").is_file()
    assert Path(tmp_path, f"{CURVES}.nc").is_file()
    assert Path(tmp_path, f"{HAZARD}.nc").is_file()
    assert Path(tmp_path, EXPOSURE, "exposure.nc").is_file()
    # Assert the variables in the settings
    assert len(model.config.data.vulnerability.variables) == 1
    assert len(model.config.data.hazard.variables) == 1
    assert len(model.config.data.exposure.variables) == 2
