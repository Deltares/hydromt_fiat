import math
import re
from functools import wraps
from pathlib import Path
from typing import Callable

import geopandas as gpd
import pandas as pd
import pytest
import xarray as xr
from botocore.exceptions import BotoCoreError, ClientError
from hydromt import DataCatalog
from hydromt.gis import full_from_transform
from hydromt.readers import open_nc
from requests.exceptions import ConnectionError, RequestException
from shapely.geometry import box
from urllib3.exceptions import HTTPError

from hydromt_fiat import FIATModel
from hydromt_fiat.data import fetch_data
from hydromt_fiat.utils import CURVE, SQUARE__ID

CACHE_DIR = Path(Path(__file__).parents[1], ".cache")


def check_connection(error: bool = True):
    def outer(fn):
        @wraps(fn)
        def inner(*args, **kwargs):
            try:
                r = fn(*args, **kwargs)
            except (
                HTTPError,
                OSError,
                RequestException,
                BotoCoreError,
                ClientError,
            ) as e:
                if not error:
                    pytest.skip(reason="Connection timeout..")
                    return
                raise ConnectionError(
                    "Failed to download test data, check your connection"
                ) from e
            else:
                return r

        return inner

    return outer


## Build data
@pytest.fixture(scope="session")
@check_connection()
def build_data_path() -> Path:  # The HydroMT-FIAT build data w/ catalog
    # Fetch the data
    p = fetch_data("test-build-data", cache_dir=CACHE_DIR)
    assert Path(p, "buildings", "buildings.fgb").is_file()
    return p


@pytest.fixture(scope="session")
def build_data_catalog_path(build_data_path: Path) -> Path:
    p = Path(build_data_path, "data_catalog.yml")
    assert p.is_file()
    return p


@pytest.fixture(scope="session")
def build_region_path(build_data_path: Path) -> Path:
    p = Path(build_data_path, "region.geojson")
    assert p.is_file()
    return p


@pytest.fixture(scope="session")
def build_region_small_path(build_data_path: Path) -> Path:
    p = Path(build_data_path, "region_small.geojson")
    assert p.is_file()
    return p


@pytest.fixture
def build_region(build_region_path: Path) -> gpd.GeoDataFrame:
    gdf = gpd.read_file(build_region_path)
    assert len(gdf) == 1
    return gdf


@pytest.fixture
def build_region_small(build_region_small_path: Path) -> gpd.GeoDataFrame:
    gdf = gpd.read_file(build_region_small_path)
    assert len(gdf) == 1
    return gdf


@pytest.fixture(scope="session")
def build_data_catalog(build_data_catalog_path: Path) -> DataCatalog:
    dc = DataCatalog(build_data_catalog_path)
    assert "buildings" in dc.sources
    return dc


## Global data
@pytest.fixture(scope="session")
@check_connection()
def global_data_path() -> Path:  # The HydroMT-FIAT build data w/ catalog
    # Fetch the data
    p = fetch_data("global-data", cache_dir=CACHE_DIR)
    assert Path(p, "exposure", "jrc_damage_values.csv").is_file()
    return p


@pytest.fixture(scope="session")
def global_data_catalog_path(global_data_path: Path) -> Path:
    p = Path(global_data_path, "data_catalog.yml")
    assert p.is_file()
    return p


@pytest.fixture(scope="session")
def global_data_catalog(global_data_catalog_path: Path) -> DataCatalog:
    dc = DataCatalog(global_data_catalog_path)
    assert "osm_buildings" in dc.sources
    return dc


## Model data
@pytest.fixture(scope="session")
@check_connection()
def model_data_path() -> Path:
    # Fetch the data
    p = fetch_data("fiat-model", cache_dir=CACHE_DIR)
    assert len(list(p.iterdir())) != 0
    return p


@pytest.fixture
def exposure_vector(model_data_path: Path) -> gpd.GeoDataFrame:
    p = Path(model_data_path, "exposure", "buildings.fgb")
    assert p.is_file()
    gdf = gpd.read_file(p)
    assert len(gdf) != 0
    return gdf


@pytest.fixture
def exposure_grid(model_data_path: Path) -> xr.Dataset:
    p = Path(model_data_path, "exposure", "spatial.nc")
    assert p.is_file()
    ds = open_nc(p, mask_and_scale=False)
    assert len(ds.data_vars) != 0
    return ds


@pytest.fixture
def hazard(model_data_path: Path) -> xr.Dataset:
    p = Path(
        model_data_path,
        "hazard.nc",
    )
    assert p.is_file()
    ds = open_nc(p, mask_and_scale=False)
    assert len(ds.data_vars) != 0
    return ds


@pytest.fixture
def vulnerability_curves(model_data_path: Path) -> xr.Dataset:
    p = Path(model_data_path, "curves.nc")
    assert p.is_file()
    ds = open_nc(p)
    assert len(ds) != 0
    return ds


@pytest.fixture
def vulnerability_curves_df(vulnerability_curves: xr.Dataset) -> pd.DataFrame:
    df = vulnerability_curves.default.to_pandas()
    df.index.name = "depth"
    df.columns.name = None
    return df.reset_index()


@pytest.fixture(scope="session")
def vulnerability_identifiers(model_data_path: Path) -> xr.Dataset:
    p = Path(model_data_path, "curves_id.nc")
    assert p.is_file()
    ds = open_nc(p)
    assert len(ds) != 0
    return ds


@pytest.fixture(scope="session")
def vulnerability_identifiers_df(
    vulnerability_identifiers: xr.Dataset,
) -> pd.DataFrame:
    ds = vulnerability_identifiers
    # Translate to pandas dataframe and reset the multiindex
    df = ds["curve_default"].to_dataframe().reset_index()

    # Substitute the column names by generic ones
    pattern = re.compile("(.*)_default")
    default_col_names = [pattern.findall(item)[0] for item in df.columns]
    df = df.rename(dict(zip(df.columns, default_col_names)), axis=1)
    df = df.dropna(subset=CURVE, how="any")
    return df


## Model data (clipped)
@pytest.fixture(scope="session")
@check_connection()
def model_data_clipped_path() -> Path:
    # Fetch the data
    p = fetch_data("fiat-model-c", cache_dir=CACHE_DIR)
    assert len(list(p.iterdir())) != 0
    return p


@pytest.fixture
def exposure_vector_clipped(model_data_clipped_path: Path) -> gpd.GeoDataFrame:
    p = Path(model_data_clipped_path, "exposure", "buildings.fgb")
    assert p.is_file()
    gdf = gpd.read_file(p)
    assert len(gdf) != 0
    return gdf


@pytest.fixture
def exposure_vector_clipped_for_damamge(
    exposure_vector_clipped: gpd.GeoDataFrame,
) -> gpd.GeoDataFrame:
    exposure_vector_clipped = exposure_vector_clipped.drop(
        [
            "cost_type",
            "max_damage_structure",
            "max_damage_content",
            "elevation",
        ],
        axis=1,
    )
    return exposure_vector_clipped


@pytest.fixture
def exposure_vector_clipped_for_link(
    exposure_vector_clipped_for_damamge: gpd.GeoDataFrame,
) -> gpd.GeoDataFrame:
    exposure_vector_clipped_for_damamge = exposure_vector_clipped_for_damamge.drop(
        [
            "fn_damage_structure",
            "fn_damage_content",
        ],
        axis=1,
    )
    return exposure_vector_clipped_for_damamge


@pytest.fixture
def exposure_vector_clipped_split_path(
    tmp_path: Path,
    exposure_vector_clipped: gpd.GeoDataFrame,
) -> Path:
    p = Path(tmp_path, "foo.fgb")
    # Seperate the geometry data
    geom = exposure_vector_clipped.loc[:, ["object_id", "geometry"]]
    geom.to_file(p)
    assert p.is_file()
    # Separate the tabular data
    cols = exposure_vector_clipped.columns.values.tolist()
    cols.remove("geometry")
    data = exposure_vector_clipped.loc[:, cols]
    data.to_csv(p.with_suffix(".csv"), index=False)
    assert p.with_suffix(".csv").is_file()
    return p


@pytest.fixture
def exposure_grid_clipped(model_data_clipped_path: Path) -> xr.Dataset:
    p = Path(model_data_clipped_path, "exposure", "spatial.nc")
    assert p.is_file()
    ds = open_nc(p, mask_and_scale=False)
    assert len(ds.data_vars) != 0
    return ds


@pytest.fixture
def hazard_clipped(model_data_clipped_path: Path) -> xr.Dataset:
    p = Path(
        model_data_clipped_path,
        "hazard.nc",
    )
    assert p.is_file()
    ds = open_nc(p, mask_and_scale=False)
    assert len(ds.data_vars) != 0
    return ds


## OSM data
@pytest.fixture(scope="session")
@check_connection()
def osm_data_path() -> Path:
    # Fetch the data
    p = fetch_data("osmnx", cache_dir=CACHE_DIR)
    assert len(list(p.iterdir())) != 0
    return p


## Models and mocked objects
@pytest.fixture
def model(
    tmp_path: Path,
    build_data_catalog_path: Path,
    global_data_catalog_path: Path,
) -> FIATModel:
    model = FIATModel(
        tmp_path,
        mode="w",
        data_libs=[build_data_catalog_path, global_data_catalog_path],
    )
    return model


@pytest.fixture
def model_with_region(
    model: FIATModel,
    build_region_small: Path,
) -> FIATModel:
    model.set_region(build_region_small)
    return model


## Extra data structures
@pytest.fixture
def box_geometry() -> gpd.GeoDataFrame:
    geom = gpd.GeoDataFrame(
        geometry=[box(4.355, 52.035, 4.365, 52.045)],
        crs=4326,
    )
    return geom


@pytest.fixture
def config_dummy(tmp_path: Path) -> dict:
    data = {
        "type": "geom",
        "threads": 4,
        "hazard": {
            "file": Path(tmp_path, "foo.nc"),
            "rp": [1, 2, 3],
            "variables": [{"name": "a", "type": "water_depth", "rp": 1}],
        },
        "vulnerability": {
            "file": Path("foo.csv"),
            "variables": [
                {
                    "name": "default",
                    "method": "flood.depth",
                    "types": {"depth_default": "water_depth"},
                }
            ],
        },
        "exposure": [{"file": "foo.fgb", "variables": {"vulnerability": "default"}}],
    }
    return data


@pytest.fixture
def exposure_cost_dict() -> dict[str, float]:
    data = {
        "residential_structure": 294.910236432,
        "residential_content": 147.455118216,
        "commercial_structure": 319.45019868,
        "commercial_content": 319.45019868,
        "industrial_structure": 217.356427584,
        "industrial_content": 326.034641376,
        "unknown_structure": 277.238954232,
        "unknown_content": 249.51505880880003,
    }
    return data


@pytest.fixture
def exposure_cost_link() -> pd.DataFrame:
    df = pd.DataFrame(
        data={
            "object_type": ["residential", "commercial", "industrial", "unknown"],
            "cost_type": ["residential", "commercial", "industrial", "unknown"],
        }
    )
    return df


@pytest.fixture
def rename_vulnerability() -> Callable[[xr.Dataset, str], xr.Dataset]:
    # Rename the default vulnerability (curves or identifiers) dataset to another name
    def _factory(ds: xr.Dataset, name: str) -> xr.Dataset:
        return ds.rename({k: k.replace("default", name) for k in ds.variables})

    return _factory


@pytest.fixture
def vector_grid(exposure_vector_clipped: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    bbox = exposure_vector_clipped.total_bounds
    # Get the sizes in y and x directions
    dy = bbox[3] - bbox[1]
    dx = bbox[2] - bbox[0]
    res = 100

    # Setup the vector grid
    vg: gpd.GeoDataFrame = full_from_transform(
        transform=(res, 0.0, bbox[0], 0.0, -res, bbox[3]),
        shape=(math.ceil(dy / res), math.ceil(dx / res)),
        crs=exposure_vector_clipped.crs,
    ).raster.vector_grid()
    vg[SQUARE__ID] = range(len(vg))

    # Return the vector grid
    return vg
