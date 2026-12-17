"""Workflow utilities."""

import logging

import geopandas as gpd
import pandas as pd
import xarray as xr

from hydromt_fiat.utils import INDEX, VALUE

logger = logging.getLogger(f"hydromt.{__name__}")


def ensure_dataset(
    data: xr.DataArray | xr.Dataset,
    name: str | None = None,
) -> xr.Dataset:
    """Ensure data is of xarray dataset type.

    Parameters
    ----------
    data : xr.DataArray | xr.Dataset
        The data, either a data array or a dataset.
    name : str | None, optional
        The name of the array if the data is of type data array, by default None.

    Returns
    -------
    xr.Dataset
        Dataset.
    """
    # First check the input and typing
    if isinstance(data, xr.DataArray):
        logger.debug("Converting the data array to a dataset")
        if data.name is None and name is None:
            raise ValueError("DataArray can't be set without a name")
        data.name = name or data.name
        data = data.to_dataset()
    if not isinstance(data, xr.Dataset):
        raise TypeError(f"Wrong input data type: '{data.__class__.__name__}'")
    return data


def process_table(
    table: gpd.GeoDataFrame | pd.DataFrame | dict[str, float | int],
    column_name: str = VALUE,
    index_name: str = INDEX,
    transpose: bool = True,
    select: str | None = None,
) -> pd.DataFrame:
    """Process the exposure cost table data.

    Parameters
    ----------
    table : gpd.GeoDataFrame | pd.DataFrame | dict[str, float | int]
        The tablular data, which can be provided as a DataFrame
        or a dictionary. The dictionary should have the object types as keys and the
        corresponding cost values as values.
    column_name : str, optional
        The name of the column when a dictionary is provided as input.
        By default 'value'.
    index_name : str, optional
        The name of the index column when a DataFrame is provided as input. It is also
        set as the name of index column (keys) when a dictionary is provided.
        By default 'index'.
    transpose : bool, optional
        Whether or not to transpose the table. Handy in some situations not so much in
        others. By default True.
    select : str, optional
        Selection query to filter the table. By default None.

    Returns
    -------
    gpd.GeoDataFrame | pd.DataFrame
        The processed table as a DataFrame.
    """
    # If the table is in dict format, convert it to a DataFrame
    if isinstance(table, dict):
        table = pd.DataFrame.from_dict(
            table, orient="index", columns=[column_name]
        ).reset_index(names=index_name)
        # Return the dataframe
        return table

    # Create a query from the kwargs
    if select is not None:
        n_before = len(table)
        table = table.query(select)
        logger.info(
            f"Selection query '{select}' returned {len(table)} of {n_before} entries"
        )
        # Check if the resulting DataFrame is empty after selection
        if len(table) == 0:
            raise ValueError(
                f"Selection query ({select}) resulted in no remaining data",
            )
        # Transpose the cost table, rename index to object_type to easily merge
        # This is not the object type, but the specific max costs of that element.
        if transpose:
            table = table.T.reset_index(names=index_name)

    return table
