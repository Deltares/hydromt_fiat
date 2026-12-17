import logging
import re
from unittest.mock import MagicMock

import geopandas as gpd
import numpy as np
import pytest
from pydantic import ValidationError
from pyproj.crs import CRS
from pytest_mock import MockerFixture
from shapely.geometry import box

from hydromt_fiat import FIATModel
from hydromt_fiat.components.geom import GeomsComponent
from hydromt_fiat.settings.exposure import ExposureGeometryVariable
from hydromt_fiat.settings.variables import Variable

# Overwrite the abstractmethods to be able to initialize it
GeomsComponent.__abstractmethods__ = set()


def test_geom_component_empty(
    mock_model: MagicMock,
):
    # Set up the component
    component = GeomsComponent(model=mock_model("geom"))

    # Assert the current state
    assert component._data is None
    assert isinstance(component.data, dict)  # After initializing
    assert len(component.data) == 0


def test_geom_component_data_attrs(
    mock_model: MagicMock,
):
    # Set up the component
    component = GeomsComponent(model=mock_model("geom"))

    # Assert the current state
    assert component._data_attrs is None
    assert component.data_attrs == {}  # After initializing


def test_geom_component__assert_entry(
    mock_model: MagicMock,
):
    # Set up the component
    component = GeomsComponent(model=mock_model)

    # Set data like a dummy
    component._data = {"foo": gpd.GeoDataFrame()}  #

    # Assert it's fine to call foo
    component._assert_entry(name="foo")


def test_geom_component__assert_entry_errors(
    mock_model: MagicMock,
):
    # Set up the component
    component = GeomsComponent(model=mock_model)
    # Set data like a dummy
    component._data = {"foo": gpd.GeoDataFrame(), "bar": 2}

    # Data name not present
    with pytest.raises(
        RuntimeError,
        match=re.escape(
            "Choose from already present geometries: ['foo'] \
i.e. a GeoDataFrame or run the appropriate `create` method with 'baz' as input"
        ),
    ):
        component._assert_entry(name="baz")

    # Wrong type
    with pytest.raises(
        RuntimeError,
        match=re.escape(
            "Choose from already present geometries: ['foo'] \
i.e. a GeoDataFrame or run the appropriate `create` method with 'bar' as input"
        ),
    ):
        component._assert_entry(name="bar")


def test_geom_component_clear(
    mocker: MockerFixture,
    mock_model: MagicMock,
    exposure_vector: gpd.GeoDataFrame,
):
    # Set up the component, with a concrete variable settings class
    mocker.patch.object(GeomsComponent, "_variable", Variable)
    component = GeomsComponent(model=mock_model("geom"))

    # Set data like a dummy
    component._data = {"foo": exposure_vector}
    component.set_attrs("foo", {})
    # Assert the current state, i.e. amount of rows
    assert len(component.data) == 1
    assert len(component.data_attrs) == 1

    # Call the clear method
    component.clear()
    # Assert the state after
    assert len(component.data) == 0
    assert component.data_attrs == {}


def test_geom_component_clip(
    mock_model: MagicMock,
    build_region_small: gpd.GeoDataFrame,
    exposure_vector: gpd.GeoDataFrame,
):
    # Set up the component
    component = GeomsComponent(model=mock_model)

    # Set data like a dummy
    component._data = {"foo": exposure_vector}
    # Assert the current state, i.e. amount of rows
    assert component.data["foo"].shape[0] == 543
    # Assert equal crs
    assert exposure_vector.crs == build_region_small.crs

    # Call the clipping method using a smaller region
    ds = component.clip(geom=build_region_small)
    # Assert the output
    assert ds["foo"].shape[0] == 12


def test_geom_component_clip_srs(
    mock_model: MagicMock,
    build_region_small: gpd.GeoDataFrame,
    exposure_vector: gpd.GeoDataFrame,
):
    # Set up the component
    component = GeomsComponent(model=mock_model)

    # Set data like a dummy
    component._data = {"foo": exposure_vector}
    # Assert the current state, i.e. amount of rows
    assert component.data["foo"].shape[0] == 543

    # Reproject the region
    build_region_small.to_crs(4326, inplace=True)
    # Assert that the crs is not equal
    assert exposure_vector.crs != build_region_small.crs

    # Call the clipping method using a smaller region
    ds = component.clip(geom=build_region_small)
    # Assert the output
    assert ds["foo"].shape[0] == 12


def test_geom_component_clip_no_data(
    mock_model: MagicMock,
    build_region_small: gpd.GeoDataFrame,
):
    # Set up the component
    component = GeomsComponent(model=mock_model("geom"))
    # Assert the current state
    assert component._data is None

    # Call the clipping method using a smaller region
    ds = component.clip(geom=build_region_small)
    # Assert that there is no output
    assert ds is None


def test_geom_component_clip_contains(
    mock_model: MagicMock,
    exposure_vector: gpd.GeoDataFrame,
):
    # Set up the component
    component = GeomsComponent(model=mock_model)
    # Setup a region that cuts through some of the geometries
    bounds_a = exposure_vector.geometry[61].bounds
    bounds_b = exposure_vector.geometry[63].bounds
    region = gpd.GeoDataFrame(
        geometry=[
            box(
                min(bounds_a[0], bounds_b[0]) - 1,
                min(bounds_a[1], bounds_b[1]) - 1,
                (bounds_b[0] + bounds_b[2]) / 2,
                max(bounds_a[3], bounds_b[3]) + 1,
            )
        ],
        crs=exposure_vector.crs,
    )

    # Set data like a dummy
    component._data = {"foo": exposure_vector}
    # Assert that more geometries intersect the region than are contained by it
    assert exposure_vector.intersects(region.geometry[0]).sum() == 3

    # Call the clipping method
    ds = component.clip(geom=region)
    # Assert that only geometries fully within the region are kept, and not cut
    assert ds["foo"].shape[0] == 1
    assert ds["foo"].index.tolist() == [61]
    assert ds["foo"].geometry.equals(exposure_vector.geometry[[61]])


def test_geom_component_clip_inplace(
    mock_model: MagicMock,
    build_region_small: gpd.GeoDataFrame,
    exposure_vector: gpd.GeoDataFrame,
):
    # Set up the component
    component = GeomsComponent(model=mock_model)

    # Set data like a dummy
    component._data = {"foo": exposure_vector}
    # Assert the current state
    assert component.data["foo"].shape[0] == 543

    # Call the clipping method using a smaller region
    ds = component.clip(geom=build_region_small, inplace=True)
    # Assert that the output is None but the shape of the component data changed
    assert ds is None
    assert component.data["foo"].shape[0] == 12


def test_geom_component_query(
    mock_model: MagicMock,
    exposure_vector_clipped: gpd.GeoDataFrame,
):
    # Set up the component
    component = GeomsComponent(model=mock_model)

    # Set data like a dummy
    component._data = {"foo": exposure_vector_clipped}
    # Assert the current state, i.e. amount of rows
    assert component.data["foo"].shape[0] == 12

    # Call the query method
    component.query(geom_name="foo", query="object_id < 5")
    # Assert the state after
    assert component.data["foo"].shape[0] == 5
    assert component.data["foo"]["object_id"].max() == 4
    # Assert the index is reset
    assert component.data["foo"].index.tolist() == [0, 1, 2, 3, 4]


def test_geom_component_query_errors(
    mock_model: MagicMock,
):
    # Set up the component
    component = GeomsComponent(model=mock_model("geom"))

    # Data name not present
    with pytest.raises(
        RuntimeError,
        match="Choose from already present geometries",
    ):
        component.query(geom_name="foo", query="object_id < 5")


def test_geom_component_reproject(
    mock_model: MagicMock,
    build_region: gpd.GeoDataFrame,
):
    # Setup the component
    component = GeomsComponent(model=mock_model)
    # Set data like a dummy
    component._data = {"ds1": build_region}
    # Assert the current state
    assert component.data["ds1"].crs.to_epsg() == 4326
    np.testing.assert_almost_equal(
        component.data["ds1"].exterior[0].xy[0][0], desired=4.384, decimal=3
    )

    # Call the reproject method
    ds = component.reproject(crs=28992)
    # Assert the output
    assert ds["ds1"].crs.to_epsg() == 28992
    np.testing.assert_almost_equal(
        ds["ds1"].exterior[0].xy[0][0], desired=86046.470, decimal=3
    )


def test_geom_component_reproject_inplace(
    mock_model: MagicMock,
    build_region: gpd.GeoDataFrame,
):
    # Setup the component
    component = GeomsComponent(model=mock_model)
    # Set data like a dummy
    component._data = {"ds1": build_region}
    # Assert the current state
    assert component.data["ds1"].crs.to_epsg() == 4326
    np.testing.assert_almost_equal(
        component.data["ds1"].exterior[0].xy[0][0], desired=4.384, decimal=3
    )

    # Call the reproject method
    ds = component.reproject(crs=CRS.from_epsg(28992), inplace=True)
    # Assert the output
    assert ds is None
    assert component.data["ds1"].crs.to_epsg() == 28992
    np.testing.assert_almost_equal(
        component.data["ds1"].exterior[0].xy[0][0], desired=86046.470, decimal=3
    )


def test_geom_component_reproject_nothing(
    mock_model: MagicMock,
    build_region: gpd.GeoDataFrame,
):
    # Setup the component
    component = GeomsComponent(model=mock_model)
    # Set data like a dummy
    component._data = {"ds1": build_region}
    # Assert the current state
    assert component.data["ds1"].crs.to_epsg() == 4326
    id_before = id(component.data["ds1"])

    # Call the reproject method
    ds = component.reproject(crs="EPSG:4326")
    # Assert the output
    assert ds["ds1"].crs.to_epsg() == 4326  # Still
    assert id_before == id(ds["ds1"])  # Same dataset, nothing happened


def test_geom_component_sample(
    model_with_region: FIATModel,
    exposure_vector_clipped: gpd.GeoDataFrame,
):
    # Set up the component
    component = GeomsComponent(model=model_with_region)

    # Set data like a dummy
    component._data = {"foo": exposure_vector_clipped}
    assert "depth" not in component.data["foo"].columns

    # Call the sample method
    component.sample(
        geom_name="foo",
        grid_fname="flood_event",
        column_name="depth",
    )
    # Assert the state after
    assert "depth" in component.data["foo"].columns
    assert component.data["foo"].shape[0] == 12
    np.testing.assert_almost_equal(
        component.data["foo"]["depth"].mean(),
        desired=1.786,
        decimal=3,
    )


def test_geom_component_sample_method(
    model_with_region: FIATModel,
    exposure_vector_clipped: gpd.GeoDataFrame,
):
    # Set up the component
    component = GeomsComponent(model=model_with_region)

    # Set data like a dummy
    component._data = {"foo": exposure_vector_clipped}

    # Call the sample method with a zonal statistic
    component.sample(
        geom_name="foo",
        grid_fname="flood_event",
        column_name="depth",
        method="max",
    )
    # Assert the state after
    np.testing.assert_almost_equal(
        component.data["foo"]["depth"].mean(),
        desired=1.887,
        decimal=3,
    )


def test_geom_component_sample_fill_value(
    model_with_region: FIATModel,
    exposure_vector_clipped: gpd.GeoDataFrame,
):
    # Set up the component
    component = GeomsComponent(model=model_with_region)

    # Set data like a dummy
    component._data = {"foo": exposure_vector_clipped}

    # Call the sample method with a selection and a fill value
    component.sample(
        geom_name="foo",
        grid_fname="flood_event",
        column_name="depth",
        select="object_type == 'industrial'",
        fill_value=-1,
    )
    # Assert the state after, the not selected geometries are filled
    selected = component.data["foo"]["object_type"] == "industrial"
    assert (component.data["foo"].loc[~selected, "depth"] == -1).all()
    assert (component.data["foo"].loc[selected, "depth"] != -1).all()


def test_geom_component_sample_select(
    model_with_region: FIATModel,
    exposure_vector_clipped: gpd.GeoDataFrame,
):
    # Set up the component
    component = GeomsComponent(model=model_with_region)

    # Set data like a dummy
    component._data = {"foo": exposure_vector_clipped}

    # Call the sample method with a selection
    component.sample(
        geom_name="foo",
        grid_fname="flood_event",
        column_name="depth",
        select="object_type == 'industrial'",
    )
    # Assert the state after, only the selected geometries are sampled
    selected = component.data["foo"]["object_type"] == "industrial"
    assert selected.sum() == 4
    assert component.data["foo"].loc[selected, "depth"].notna().all()


def test_geom_component_sample_errors(
    model_with_region: FIATModel,
):
    # Set up the component
    component = GeomsComponent(model=model_with_region)

    # Data name not present
    with pytest.raises(
        RuntimeError,
        match="Choose from already present geometries",
    ):
        component.sample(
            geom_name="foo",
            grid_fname="flood_event",
            column_name="depth",
        )


def test_geom_component_set(
    caplog: pytest.LogCaptureFixture,
    mock_model: MagicMock,
    build_region: gpd.GeoDataFrame,
):
    caplog.set_level(logging.INFO)
    # Setup the component
    component = GeomsComponent(model=mock_model("geom"))
    assert len(component.data) == 0  # No data yet

    # Add a geometry dataset
    component.set(data=build_region, name="ds1")

    # Assert that it's there
    assert len(component.data) == 1
    assert "ds1" in component.data

    # Overwrite with the same dataset, should produce no warning
    component.set(data=build_region, name="ds1", replace=False)
    assert "Replacing geometry data: ds1" not in caplog.text

    # Overwrite, but with a copy, should produce a warning
    component.set(data=build_region.copy(), name="ds1")
    assert "Replacing geometry data: ds1" in caplog.text


def test_geom_component_region(
    build_region: gpd.GeoDataFrame,
    box_geometry: gpd.GeoDataFrame,
    mock_model: MagicMock,
):
    # Setup the component
    component = GeomsComponent(model=mock_model("geom"))
    assert component.region is None

    # Set a second dataset
    component.set(data=build_region, name="ds1")

    # Assert the content
    assert component.region is not None
    np.testing.assert_array_almost_equal(
        component.region.total_bounds,
        [4.371, 51.966, 4.408, 51.997],
        decimal=3,
    )

    # Add a second geometry to lying completely outside of the first one
    component.set(data=box_geometry, name="ds2")

    # Assert the region is larger now, eye test
    np.testing.assert_array_almost_equal(
        component.region.total_bounds,
        [4.355, 51.966, 4.408, 52.045],
        decimal=3,
    )


def test_geom_component_set_attrs(
    mocker: MockerFixture,
    mock_model: MagicMock,
):
    # Setup the component, with a concrete variable settings class
    mocker.patch.object(GeomsComponent, "_variable", Variable)
    component = GeomsComponent(model=mock_model("geom"))
    assert len(component.data_attrs) == 0  # No attributes yet

    # Set the attributes of a dataset
    component.set_attrs("ds1", {})

    # Assert the state, the name is added to the attributes
    assert len(component.data_attrs) == 1
    assert component.data_attrs["ds1"].name == "ds1"

    # Set the attributes once more, this replaces the entry
    previous = component.data_attrs["ds1"]
    component.set_attrs("ds1", {})

    # Assert the state
    assert len(component.data_attrs) == 1
    assert component.data_attrs["ds1"] is not previous

    # Update the entry, this keeps the same entry
    previous = component.data_attrs["ds1"]
    component.set_attrs("ds1", {}, update=True)

    # Assert the state
    assert len(component.data_attrs) == 1
    assert component.data_attrs["ds1"] is previous


def test_geom_component_set_attrs_update_append(
    mocker: MockerFixture,
    mock_model: MagicMock,
):
    # Setup the component, with a variable settings class that holds a list
    mocker.patch.object(GeomsComponent, "_variable", ExposureGeometryVariable)
    component = GeomsComponent(model=mock_model("geom"))
    component.set_attrs("ds1", {"vulnerability": "default"})
    assert component.data_attrs["ds1"].impact_type == ["damage"]

    # Update the entry with another impact type
    component.set_attrs("ds1", {"impact_type": ["affected"]}, update=True)

    # Assert the state, the list is extended instead of replaced
    assert component.data_attrs["ds1"].impact_type == ["damage", "affected"]
    assert component.data_attrs["ds1"].vulnerability == "default"

    # Without update the entry is replaced altogether
    component.set_attrs("ds1", {"vulnerability": "default"})
    assert component.data_attrs["ds1"].impact_type == ["damage"]


def test_geom_component_set_attrs_errors(
    mocker: MockerFixture,
    mock_model: MagicMock,
):
    # Setup the component, with a concrete variable settings class
    mocker.patch.object(GeomsComponent, "_variable", Variable)
    component = GeomsComponent(model=mock_model("geom"))

    # Unknown settings are not allowed
    with pytest.raises(ValidationError):
        component.set_attrs("ds1", {"bar": 1})
