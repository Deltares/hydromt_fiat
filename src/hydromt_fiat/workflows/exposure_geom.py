"""Exposure geometry workflows."""

import logging
from typing import Any

import geopandas as gpd
import numpy as np
import numpy.typing as npt
import pandas as pd

from hydromt_fiat.settings.exposure import ExposureGeometry
from hydromt_fiat.utils import (
    CURVE,
    DEFAULT,
    FN,
    GEOMETRY,
    IMPACT__SUBTYPE,
    IMPACT__TYPE,
    OBJECT__ID,
    OBJECT__TYPE,
)
from hydromt_fiat.workflows.impact import filter_impact

__all__ = [
    "exposure_geoms_add_columns",
    "exposure_geoms_setup",
    "exposure_geoms_link_vulnerability",
    "infer_exposure_geom_attrs",
]

logger = logging.getLogger(f"hydromt.{__name__}")


def _guess_object_type_columns(
    columns: pd.Index,
    dtypes: pd.Series,
) -> str | None:
    """Quick guess of the object type column."""
    if any(dtypes == "str"):
        return columns[dtypes.tolist().index("str")]
    col = columns[0]
    if dtypes[col].name == "geometry":
        return None
    return col


def infer_exposure_geom_attrs(
    name: str,
    settings: list[ExposureGeometry] | None = None,
) -> dict[str, Any]:
    """Infer exposure geometry data (settings) attributes.

    Parameters
    ----------
    name : str
        The exposure geometry name.
    settings : list[ExposureGeometry] | None, optional
        The attributes currently present in the settings file, by default None.

    Returns
    -------
    dict[str, Any]
        The attributes.
    """
    attrs = dict(vulnerability=DEFAULT)
    # Get the corresponding settings entry
    if settings is None:
        return attrs
    entry = [item.variables for item in settings if item.file.stem == name]
    # If nothing to be done, return
    if not entry:
        return attrs
    # Otherwise set from settings
    logger.debug(f"Inferring the attributes of '{name}' from the settings")
    attrs = entry[0].model_dump(exclude_none=True)
    return attrs


def exposure_geoms_setup(
    exposure_data: gpd.GeoDataFrame,
    exposure_link: pd.DataFrame | None = None,
    *,
    exposure_object_type_column: str | None = None,
    exposure_object_type_fill: str | None = None,
    strip: bool = False,
    keep: list[str] | None = None,
) -> gpd.GeoDataFrame:
    """Prep the raw exposure data for later fuctions/ methods.

    Here the exposure type can be mapped for better linking later on.

    Parameters
    ----------
    exposure_data : gpd.GeoDataFrame
        The raw exposure data.
    exposure_link : pd.DataFrame, optional
        A custom mapping to table to first translate the exposure types in order to
        better link with the vulnerability data. A translation layer really.
        By default None.
    exposure_object_type_column : str, optional
        The name of column that specifies the object type, e.g. occupancy type. If not
        provided, it is assumed that the object type is defined by the first column
        containing string values (text), by default None.
    exposure_object_type_fill : str, optional
        Value to which missing entries in the exposure type column will be mapped to,
        if provided. By default None

    Returns
    -------
    gpd.GeoDataFrame
        The resulting exposure data.
    """
    logger.info("Setting up the exposure data for further use")
    # Some checks
    exposure_object_type_column = (
        exposure_object_type_column
        or _guess_object_type_columns(
            columns=exposure_data.columns,
            dtypes=exposure_data.dtypes,
        )
    )
    if exposure_object_type_column not in exposure_data:
        raise KeyError(f"{exposure_object_type_column} not found in the exposure data")
    if exposure_link is None:
        logger.warning(
            "No exposure link table provided, \
defaulting to exposure data object type"
        )
        exposure_link = pd.DataFrame(
            {
                exposure_object_type_column: exposure_data[
                    exposure_object_type_column
                ].values,
                OBJECT__TYPE: exposure_data[exposure_object_type_column].values,
            }
        )
    if exposure_object_type_column not in exposure_link:
        raise KeyError(
            f"{exposure_object_type_column} not found in the provided linking data"
        )
    logger.info(f"Column containing the object type: '{exposure_object_type_column}'")
    # Strip everything away when wanted, except for the object type column
    # And optional provided columns
    if strip:
        exposure_data = exposure_data[
            [exposure_object_type_column, GEOMETRY] + (keep or [])
        ]
    # Make sure that there are no duplicated in the linking
    exposure_link = exposure_link.drop_duplicates(
        exposure_object_type_column,
        keep="first",
    )
    # Drop the row with None as key, prevents duplicates later
    exposure_link = exposure_link.dropna(subset=exposure_object_type_column)
    # Also drop the remaining unused columns
    exposure_link = exposure_link[[exposure_object_type_column, OBJECT__TYPE]]

    # Set the nodata fill
    if exposure_object_type_fill is not None:
        exposure_link.loc[len(exposure_link), :] = [
            None,
            exposure_object_type_fill,
        ]
        exposure_link[OBJECT__TYPE] = exposure_link.loc[:, OBJECT__TYPE].fillna(
            exposure_object_type_fill
        )

    # Store the length of the data
    data_or_size = len(exposure_data)

    # Link the data into a new column
    exposure_data = pd.merge(
        exposure_data,
        exposure_link,
        on=exposure_object_type_column,
        how="left",
        indicator=True,
        validate="many_to_many",
    )
    # Missing
    missing_data = exposure_data[exposure_data["_merge"] != "both"]
    # Remaining exposure data
    exposure_data = exposure_data[exposure_data["_merge"] == "both"]
    exposure_data = exposure_data.drop(columns="_merge")
    # Remaining size
    data_m_size = len(exposure_data)

    # Log a warning when certain features could not be merged
    if data_m_size != data_or_size:
        missing_counts = missing_data[exposure_object_type_column].value_counts(
            dropna=False
        )
        breakdown = ", ".join(f"{name!r} [{n}]" for name, n in missing_counts.items())
        logger.warning(
            f"{data_or_size - data_m_size} features could not be internally linked, "
            f"these were removed. The unmapped types were: {breakdown}"
        )

    # Return the data
    return exposure_data


def exposure_geoms_link_vulnerability(
    exposure_data: gpd.GeoDataFrame,
    vulnerability: pd.DataFrame,
    impact_type: list[str] | str,
) -> gpd.GeoDataFrame:
    """Link the exposure data to the vulnerability data.

    I.e. link the curve id's of the vulnerability to the exposure types.

    Parameters
    ----------
    exposure_data : gpd.GeoDataFrame
        The raw exposure data.
    vulnerability : pd.DataFrame
        The vulnerability identifier table to link up with.
    impact_type : str | list[str]
        The impact type(s) to link for.

    Returns
    -------
    gpd.GeoDataFrame
        The resulting exposure data linked with the vulnerability data.
    """
    logger.info("Linking the exposure data with the vulnerability data")
    # Select based on the impact type(s)
    vulnerability = filter_impact(
        vulnerability=vulnerability,
        impact_type=impact_type,
    )

    # Get the unique exposure types. Only append the subtype where a row
    # actually has one; rows without keep the bare impact type as header.
    headers = vulnerability[IMPACT__TYPE].astype(str)
    if IMPACT__SUBTYPE in vulnerability:
        sub = vulnerability[IMPACT__SUBTYPE]
        headers = headers.mask(
            sub.notna() & ~(sub == ""), headers + "_" + sub.astype(str)
        )

    # Set the current size for a check later on
    data_m_size = len(exposure_data)
    # Go through the unique new headers
    header_list = headers.unique().tolist()
    logger.info(f"Linking {len(header_list)} impact (sub)types: {header_list}")
    for header in header_list:
        link = vulnerability[headers == header][[OBJECT__TYPE, CURVE]]
        link = link.rename(
            {OBJECT__TYPE: OBJECT__TYPE, CURVE: f"{FN}_{header}"},
            axis=1,
        )
        # And merge the data
        exposure_data = exposure_data.merge(
            link.drop_duplicates(subset=OBJECT__TYPE),
            on=OBJECT__TYPE,
            how="left",
        )

    # Remove the features that don't have any linking to the vulnerability
    exposure_data = exposure_data.dropna(
        subset=[f"{FN}_{item}" for item in header_list],
        how="all",
    )

    # Check the length after vulerability merging
    data_v_size = len(exposure_data)
    if data_v_size != data_m_size:
        logger.warning(
            f"{data_m_size - data_v_size} features could not be linked to \
vulnerability data, these were removed"
        )

    # Reset the index as default for object_id
    if OBJECT__ID not in exposure_data.columns:
        exposure_data = exposure_data.reset_index(names=OBJECT__ID)

    return exposure_data


def exposure_geoms_add_columns(
    exposure_data: gpd.GeoDataFrame,
    columns: list[str],
    values: int
    | float
    | str
    | list[int | float | str]
    | npt.NDArray[np.int64 | np.float64 | np.str_],
) -> gpd.GeoDataFrame:
    """Add columms to an existing exposure dataset.

    Parameters
    ----------
    exposure_data : gpd.GeoDataFrame
        The exposure dataset.
    columns : list[str]
        List of names to be added as columns.
    values : int | float | str | list | np.ndarray
        The value(s) be set.

    Returns
    -------
    gpd.GeoDataFrame
        The exposure data with the added columns.
    """
    existing = [column for column in columns if column in exposure_data.columns]
    if existing:
        logger.info(f"Overwriting existing columns: {existing}")
    logger.debug(f"Adding columns: {columns}")
    if isinstance(values, (int, float, str, list)):
        if not isinstance(values, list):
            values = [values] * len(columns)
        for column, value in zip(columns, values):
            exposure_data[column] = value
        return exposure_data

    if len(columns) != values.shape[1]:
        raise ValueError(
            f"Length of the columns ({len(columns)}) is not the same as the length \
of the values ({values.shape[1]})."
        )

    # Set the values directly from the ndarray
    exposure_data[columns] = values

    return exposure_data
