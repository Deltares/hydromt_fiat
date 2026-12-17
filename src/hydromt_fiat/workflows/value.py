"""Calculate max potential damage based on exposure type."""

import logging

import geopandas as gpd
import numpy as np
import pandas as pd

from hydromt_fiat.gis.vector import spatial_dimensions
from hydromt_fiat.utils import (
    _INDEX,
    COST__TYPE,
    IMPACT__SUBTYPE,
    MAX,
    OBJECT__TYPE,
)
from hydromt_fiat.workflows.impact import filter_impact

__all__ = ["max_value"]

logger = logging.getLogger(f"hydromt.{__name__}")


def max_value(
    exposure_data: gpd.GeoDataFrame,
    exposure_cost_table: pd.DataFrame,
    impact_type: str,
    vulnerability: pd.DataFrame,
    exposure_cost_link: pd.DataFrame | None = None,
    per_unit: bool = True,
) -> gpd.GeoDataFrame:
    """Determine maximum monetary damage per object.

    The maximum potential monetary damage is calculated based on the area (footprint)
    of the objects. The exposure cost table should therefore contain values per square
    meter.

    Parameters
    ----------
    exposure_data : gpd.GeoDataFrame
        The existing exposure data.
    exposure_cost_table : pd.DataFrame
        The cost table.
    impact_type : str
        Type of impact, e.g. 'damage' (monetary damage).
    vulnerability : pd.DataFrame
        The vulnerability identifier table.
    exposure_cost_link : pd.DataFrame, optional
        A linking table to connect the exposure data to the exposure cost data.
        By default None.
    per_unit : str, optional
        Whether or not the value provided in the cost table are per unit length or per
        unit area. Therefore, if True, the values are multiplied by either the length
        or area of the features. By default True.

    Returns
    -------
    gpd.GeoDataFrame
        The resulting exposure data with the maximum damage included.
    """
    # Select based on the impact type(s)
    vulnerability = filter_impact(
        vulnerability=vulnerability,
        impact_type=impact_type,
    )

    # If not cost link table is defined, define it self
    if exposure_cost_link is None:
        logger.warning(
            "No cost link table provided, defaulting to the vulnerability object types"
        )
        exposure_cost_link = pd.DataFrame(
            data={
                OBJECT__TYPE: vulnerability[OBJECT__TYPE].values,
                COST__TYPE: vulnerability[OBJECT__TYPE].values,
            }
        )

    # Check for the necessary columns
    if not all(
        item in exposure_cost_link.columns for item in [OBJECT__TYPE, COST__TYPE]
    ):
        raise ValueError(
            f"Cost link table either missing {OBJECT__TYPE} or {COST__TYPE}"
        )
    # Leave only the necessary columns
    exposure_cost_link = exposure_cost_link[[OBJECT__TYPE, COST__TYPE]]
    exposure_cost_link = exposure_cost_link.drop_duplicates(subset=OBJECT__TYPE)

    # Get the unique headers corresponding to the 'exposure_type
    maintypes = vulnerability[OBJECT__TYPE].to_numpy()
    subtypes = np.full(maintypes.size, "")
    if IMPACT__SUBTYPE in vulnerability:
        sub = vulnerability[IMPACT__SUBTYPE]
        subtypes = sub.mask(
            sub.notna() & ~(sub == ""), "_" + sub.astype(str)
        ).to_numpy()
    # Combined as one string
    combined = np.array([f"{x}{y}" for x, y in zip(maintypes, subtypes)])

    # Get unique linking names
    unique_link = np.unique(combined)
    # Index the cost table
    exposure_cost_table = exposure_cost_table[
        exposure_cost_table[COST__TYPE].isin(unique_link)
    ]
    # Get the valid indices the other way around as well
    valid = np.isin(combined, exposure_cost_table[COST__TYPE])
    logger.debug(f"Found costs for {valid.sum()} of {valid.size} vulnerability types")

    # Link the cost type to the exposure data
    data_or_size = len(exposure_data)  # For size check later
    exposure_data[COST__TYPE] = (
        exposure_data[[OBJECT__TYPE]]
        .reset_index(names=_INDEX)
        .merge(
            exposure_cost_link,
            on=OBJECT__TYPE,
            how="inner",
        )
        .set_index(_INDEX)[COST__TYPE]
    )

    # Drop the data that cannnot be linked
    exposure_data = exposure_data.dropna(subset=COST__TYPE)

    # Get the area, make sure its a projected crs
    size = pd.Series(np.ones(exposure_data.shape[0]))
    if per_unit:
        size = spatial_dimensions(exposure_data)

    # Create the columns
    for st in set(subtypes):
        exposure_data[f"{MAX}_{impact_type}{st}"] = np.nan

    # Loop through the headers to set the max damage per subtype (or not)
    for mt, st in set(zip(maintypes[valid], subtypes[valid])):
        mask = exposure_data[COST__TYPE] == mt
        # Skip if main type (cost type is not found)
        if not any(mask):
            continue
        data = exposure_data[COST__TYPE][mask] + st
        # Get the costs per object
        costs_per = data.to_frame().merge(exposure_cost_table, on=COST__TYPE)
        costs_per = costs_per.drop(COST__TYPE, axis=1)
        costs_per = costs_per.squeeze()
        # Multiply by the size of the object
        costs_per *= size[mask].values

        # Set the values
        exposure_data.loc[mask, f"{MAX}_{impact_type}{st}"] = costs_per.values.astype(
            np.float64
        )

    # Check data length afterwards
    data_m_size = len(exposure_data)
    if data_or_size != data_m_size:
        logger.warning(
            f"{data_or_size - data_m_size} features could not be linked to the \
damage values, these were removed"
        )

    return exposure_data


def max_value_direct(
    exposure_data: gpd.GeoDataFrame,
    value: float | int,
    impact_type: str,
    impact_subtype: str | None = None,
    per_unit: bool = True,
) -> gpd.GeoDataFrame:
    """Set the max value from a single value directly.

    Parameters
    ----------
    exposure_data : gpd.GeoDataFrame
        The exposure data.
    value : float | int
        The maximum value.
    impact_type : str
        The impact type.
    impact_subtype : str | None, optional
        The impact subtype, by default None.
    per_unit : bool, optional
        Whether or not to apply the value per unit area, by default True.

    Returns
    -------
    gpd.GeoDataFrame
        The resulting exposure data with the maximum damage included.
    """
    # Get the area, make sure its a projected crs
    size = pd.Series(np.ones(exposure_data.shape[0]))
    if per_unit:
        size = spatial_dimensions(exposure_data)

    # Set the column header
    col_name = f"{MAX}_{impact_type}"
    if impact_subtype is not None:
        col_name += f"_{impact_subtype}"
    logger.info(f"Setting '{col_name}' to {value} (per unit: {per_unit})")

    # Add the values and return
    exposure_data.loc[:, col_name] = value * size
    return exposure_data
