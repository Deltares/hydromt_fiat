"""HydroMT-FIAT utility."""

import logging

from pint import Quantity, UnitRegistry
from pint.facets.plain import PlainQuantity

__all__ = ["create_query"]

# GLOBAL STRINGS
## BASE
ANALYSIS = "analysis"
AREA = "area"
CALC = "calc"
CATEGORIES = "categories"
CATEGORIZED = "categorized"
CONFIG = "config"
CURVE = "curve"
DAMAGE = "damage"
DATA = "data"
DEFAULT = "default"
DISTRIBUTE = "distribute"
DURATION = "duration"
EVENT = "event"
EXPOSURE = "exposure"
FILE = "file"
FN = "fn"
GEOM = "geom"
GEOMETRY = "geometry"
GRID = "grid"
HAZARD = "hazard"
ID = "id"
IMPACT = "impact"
INDEX = "index"
MAX = "max"
METHOD = "method"
MODEL = "model"
NAME = "name"
OBJECT = "object"
OUTPUT = "output"
PATH = "path"
POINT = "point"
POST = "post"
REGION = "region"
REGISTRY = "registry"
RISK = "risk"
RP = "rp"
SETTINGS = "settings"
SQUARE = "square"
SRS = "srs"
TYPE = "type"
TYPES = "types"
VALUE = "value"
VALUES = "values"
VARIABLES = "variables"
VERSION = "version"
VULNERABILITY = "vulnerability"

## Delft-FIAT
EXPOSURE__GEOM = f"{EXPOSURE}_{GEOM}"
EXPOSURE__GRID = f"{EXPOSURE}_{GRID}"
EXPOSURE_GEOM = f"{EXPOSURE}.{GEOM}"
EXPOSURE_GEOM_FILE = f"{EXPOSURE_GEOM}.{FILE}"
EXPOSURE_GRID = f"{EXPOSURE}.{GRID}"
EXPOSURE_GRID_FILE = f"{EXPOSURE_GRID}.{FILE}"
EXPOSURE_GRID_SETTINGS = f"{EXPOSURE_GRID}.{SETTINGS}"
FLOOD = "flood"
FLOOD_DEPTH = f"{FLOOD}.depth"
FLOOD_DEPTH__DURATION = f"{FLOOD}.depth_{DURATION}"
FLOOD_DEPTH__DURATION__2D = f"{FLOOD_DEPTH__DURATION}_2d"
FLOOD_LEVEL = f"{FLOOD}.level"
FN__CURVE = f"{FN}_{CURVE}"
HAZARD_FILE = f"{HAZARD}.{FILE}"
HAZARD_RP = f"{HAZARD}.{RP}"
HAZARD_SETTINGS = f"{HAZARD}.{SETTINGS}"
MODEL_CALC = f"{MODEL}.{CALC}"
MODEL_RISK = f"{MODEL}.{RISK}"
MODEL_TYPE = f"{MODEL}.{TYPE}"
OUTPUT_GEOM_NAME = f"{OUTPUT}.{GEOM}.{NAME}"
OUTPUT_GRID_NAME = f"{OUTPUT}.{GRID}.{NAME}"
OUTPUT_PATH = f"{OUTPUT}.{PATH}"
VULNERABILITY_FILE = f"{VULNERABILITY}.{FILE}"

## HydroMT-FIAT
_INDEX = f"_{INDEX}"
AREA__SQM = f"{AREA}_sqm"
COST__TYPE = f"cost_{TYPE}"
CURVE__ID = f"{CURVE}_{ID}"
CURVES = f"{CURVE}s"
EXPOSURE__TYPE = f"{EXPOSURE}_{TYPE}"
EXPOSURE__GRID__TYPE = [CATEGORIZED, DEFAULT, VALUES]
GEOMS = f"{GEOM}s"
IDENTIFIERS = "identifiers"
IMPACT__SUBTYPE = f"{IMPACT}_sub{TYPE}"
IMPACT__TYPE = f"{IMPACT}_{TYPE}"
OBJECT__TYPE = f"{OBJECT}_{TYPE}"
OBJECT__ID = f"{OBJECT}_{ID}"
SQUARE__ID = f"{SQUARE}_{ID}"
WATER__DEPTH = "water_depth"
WATER__LEVEL = "water_level"

# Unit database init
UNIT_REGISTRY: UnitRegistry = UnitRegistry()  # type: ignore[type-arg]

# Other GLOBAL stuff
BAR_FORMAT = "[{bar:40}] | {percentage:3.0f}% Completed | {elapsed}"

logger = logging.getLogger(f"hydromt.{__name__}")


def create_query(**kwargs) -> str:
    """Generate a query for a pandas DataFrame.

    Parameters
    ----------
    kwargs : dict
        Keyword arguments that are processed to a query. N.b. these are additive.

    Returns
    -------
    str
        A string containing the pandas dataframe query.
    """
    sub_queries = []
    for key, item in kwargs.items():
        if isinstance(item, (list, tuple)):
            sub_queries.append(f"{key} in {str(item)}")
            continue
        if isinstance(item, str):
            item = f"'{item}'"
        sub_queries.append(f"{key} == {str(item)}")
    query = " and ".join(sub_queries)
    logger.debug(f"Generated query: '{query}'")
    return query


def standard_unit(
    unit: str,
    default: str | None = None,
) -> PlainQuantity | Quantity:  # type: ignore[type-arg]
    """Translate unit to standard unit for category.

    Parameters
    ----------
    unit : Scalar
        A unit.
    default : str, optional
        A unit to convert to. If None, the standard unit according to pint is taken
        for each category, e.g. 'm/s' for velocity. By default None.

    Returns
    -------
    Quantity
        Quantity holding the standard unit and conversion magnitude.
    """
    # Check for the dafault unit
    quantity = UNIT_REGISTRY(unit)
    default = default or str(UNIT_REGISTRY.get_base_units(unit)[1])
    default_quantity = quantity.to(default)
    if default_quantity.magnitude == 1:
        return quantity

    # Setup for scaling
    logger.warning(
        f"Given unit ({str(quantity.units)}) does not match \
the standard/ default unit ({str(default_quantity.units)}) \
for {str(quantity.units.dimensionality)}"
    )
    return default_quantity
