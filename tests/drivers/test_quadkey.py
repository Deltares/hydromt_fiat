import logging
from pathlib import Path

import geopandas as gpd
import pytest
import shapely.geometry as sg
from hydromt.data_catalog.sources import GeoDataFrameSource
from pytest_mock import MockerFixture

from hydromt_fiat.drivers import QuadkeyVectorDriver, quadkey

URI = "https://example.com/obm/{qk}.fgb"


@pytest.fixture
def quadkey_files(tmp_path: Path) -> dict[str, Path]:
    files = {}
    for qk, x in [("120202", 4.3), ("120203", 6.3)]:
        # One point inside the mask, one point outside of the mask
        gdf = gpd.GeoDataFrame(
            {"qk": [qk, qk]},
            geometry=[sg.Point(x, 52.05), sg.Point(x, 52.5)],
            crs=4326,
        )
        files[qk] = Path(tmp_path, f"{qk}.fgb")
        gdf.to_file(files[qk])
    return files


@pytest.fixture
def quadkey_mask() -> gpd.GeoDataFrame:
    return gpd.GeoDataFrame(geometry=[sg.box(4.2, 52.0, 6.4, 52.1)], crs=4326)


def test_quadkey_driver_read(
    mocker: MockerFixture,
    quadkey_files: dict[str, Path],
    quadkey_mask: gpd.GeoDataFrame,
):
    driver = QuadkeyVectorDriver()
    mocker.patch.object(quadkey, "quadkeys_from_mask", return_value=list(quadkey_files))
    mock_cache = mocker.patch.object(
        quadkey,
        "cacheit",
        side_effect=lambda uri, cache_dir: quadkey_files[Path(uri).stem],
    )
    # Call the function
    gdf = driver.read(uris=[URI], mask=quadkey_mask)
    # Assert the output
    assert [c.kwargs["uri"] for c in mock_cache.call_args_list] == [
        "https://example.com/obm/120202.fgb",
        "https://example.com/obm/120203.fgb",
    ]
    assert isinstance(gdf, gpd.GeoDataFrame)
    assert gdf["qk"].to_list() == ["120202", "120203"]  # Only inside the mask
    assert gdf.index.to_list() == [0, 1]


def test_quadkey_driver_read_errors(
    mocker: MockerFixture,
    quadkey_mask: gpd.GeoDataFrame,
):
    driver = QuadkeyVectorDriver()
    mocker.patch.object(quadkey, "quadkeys_from_mask", return_value=[])
    # The mask does not touch any quadkeys
    with pytest.raises(ValueError, match="Mask did not touch any quadkeys"):
        driver.read(uris=[URI], mask=quadkey_mask)


def test_quadkey_driver_write(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    quadkey_mask: gpd.GeoDataFrame,
):
    driver = QuadkeyVectorDriver()
    # Test with supported extension
    fp = tmp_path / "test_data.fgb"
    p = driver.write(path=fp, gdf=quadkey_mask)
    assert Path(p) == fp
    assert fp.is_file()
    gdf = gpd.read_file(fp)
    assert gdf.equals(quadkey_mask)

    # Test with unsupported extension
    fp = tmp_path / "test_data.csv"
    caplog.set_level(logging.WARNING)
    p = driver.write(path=fp, gdf=quadkey_mask)
    assert "driver quadkey_vector has no support for extension .csv" in caplog.text
    assert Path(p).suffix == ".fgb"
    assert Path(p).is_file()


def test_quadkey_driver_datacatalog(
    mocker: MockerFixture,
    quadkey_files: dict[str, Path],
    quadkey_mask: gpd.GeoDataFrame,
):
    mocker.patch.object(quadkey, "quadkeys_from_mask", return_value=list(quadkey_files))
    mocker.patch.object(
        quadkey,
        "cacheit",
        side_effect=lambda uri, cache_dir: quadkey_files[Path(uri).stem],
    )
    # Create data catalog source for quadkey data
    source = GeoDataFrameSource(name="obm_buildings", uri=URI, driver="quadkey_vector")
    # Read the data from the source
    gdf = source.read_data(mask=quadkey_mask)
    # Assert the output
    assert isinstance(gdf, gpd.GeoDataFrame)
    assert len(gdf) == 2
