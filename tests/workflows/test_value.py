import logging
import re

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest

from hydromt_fiat.utils import DAMAGE, MAX
from hydromt_fiat.workflows import max_value, max_value_direct


def test_max_value(
    exposure_vector_clipped_for_damamge: gpd.GeoDataFrame,
    exposure_cost_table_processed: pd.DataFrame,
    vulnerability_identifiers_df: pd.DataFrame,
    caplog: pytest.LogCaptureFixture,
):
    caplog.set_level(logging.WARNING)
    # Assert that maximum damage is not already in the dataset
    assert f"{MAX}_{DAMAGE}_structure" not in exposure_vector_clipped_for_damamge

    # Call the function
    exposure_vector = max_value(
        exposure_data=exposure_vector_clipped_for_damamge,
        exposure_cost_table=exposure_cost_table_processed,
        impact_type=DAMAGE,
        vulnerability=vulnerability_identifiers_df,
    )

    # Assert the logging, no link table so the object types are used
    assert "No cost link table provided" in caplog.text

    # Assert the content
    assert f"{MAX}_{DAMAGE}_structure" in exposure_vector
    assert int(exposure_vector[f"{MAX}_{DAMAGE}_structure"].mean()) == 663194


def test_max_value_link(
    exposure_vector_clipped_for_damamge: gpd.GeoDataFrame,
    exposure_cost_table_processed: pd.DataFrame,
    vulnerability_identifiers_df: pd.DataFrame,
    exposure_cost_link: pd.DataFrame,
):
    # Call the function
    exposure_vector = max_value(
        exposure_data=exposure_vector_clipped_for_damamge,
        exposure_cost_table=exposure_cost_table_processed,
        impact_type=DAMAGE,
        vulnerability=vulnerability_identifiers_df,
        exposure_cost_link=exposure_cost_link,
    )

    # Assert the content
    assert len(exposure_vector) == 12
    assert f"{MAX}_{DAMAGE}_structure" in exposure_vector
    assert int(exposure_vector[f"{MAX}_{DAMAGE}_structure"].mean()) == 663194


def test_max_value_link_partial(
    caplog: pytest.LogCaptureFixture,
    exposure_vector_clipped_for_damamge: gpd.GeoDataFrame,
    exposure_cost_table_processed: pd.DataFrame,
    vulnerability_identifiers_df: pd.DataFrame,
    exposure_cost_link: pd.DataFrame,
):
    caplog.set_level(logging.WARNING)
    # Remove a row from the linking table
    exposure_cost_link = exposure_cost_link.drop(2)  # 2 is industrial
    # Call the function
    exposure_vector = max_value(
        exposure_data=exposure_vector_clipped_for_damamge,
        exposure_cost_table=exposure_cost_table_processed,
        impact_type=DAMAGE,
        vulnerability=vulnerability_identifiers_df,
        exposure_cost_link=exposure_cost_link,
    )

    # Assert the logging
    assert "4 features could not be linked to" in caplog.text

    # Assert the content
    assert len(exposure_vector) == 8
    assert int(exposure_vector[f"{MAX}_{DAMAGE}_structure"].mean()) == 867487


def test_max_value_link_index(
    exposure_vector_clipped_for_damamge: gpd.GeoDataFrame,
    exposure_cost_table_processed: pd.DataFrame,
    vulnerability_identifiers_df: pd.DataFrame,
    exposure_cost_link: pd.DataFrame,
):
    # Set a non-default index, in reversed order
    exposure_vector_clipped_for_damamge.index = range(112, 100, -1)
    # Remove a row from the linking table
    exposure_cost_link = exposure_cost_link.drop(2)  # 2 is industrial

    # Call the function
    exposure_vector = max_value(
        exposure_data=exposure_vector_clipped_for_damamge,
        exposure_cost_table=exposure_cost_table_processed,
        impact_type=DAMAGE,
        vulnerability=vulnerability_identifiers_df,
        exposure_cost_link=exposure_cost_link,
    )

    # Assert the content, the values are linked to the correct objects
    assert len(exposure_vector) == 8
    assert exposure_vector.index.isin(range(101, 113)).all()
    assert int(exposure_vector[f"{MAX}_{DAMAGE}_structure"].mean()) == 867487


def test_max_value_geo_crs(
    exposure_vector_clipped_for_damamge: gpd.GeoDataFrame,
    exposure_cost_table_processed: pd.DataFrame,
    vulnerability_identifiers_df: pd.DataFrame,
):
    # Call the function
    exposure_vector = max_value(
        exposure_data=exposure_vector_clipped_for_damamge.to_crs(4326),
        exposure_cost_table=exposure_cost_table_processed,
        impact_type=DAMAGE,
        vulnerability=vulnerability_identifiers_df,
    )

    # Assert the content
    assert int(exposure_vector[f"{MAX}_{DAMAGE}_structure"].mean()) == 662887


def test_max_value_no_subtype(
    exposure_vector_data_alt: gpd.GeoDataFrame,
    exposure_cost_table_processed: pd.DataFrame,
    vulnerability_identifiers_alt_df: pd.DataFrame,
):
    # Assert that maximum damage is not already in the dataset
    assert f"{MAX}_{DAMAGE}" not in exposure_vector_data_alt

    # Call the function
    exposure_vector = max_value(
        exposure_data=exposure_vector_data_alt,
        exposure_cost_table=exposure_cost_table_processed,
        impact_type=DAMAGE,
        vulnerability=vulnerability_identifiers_alt_df,
    )

    # Assert the content
    assert f"{MAX}_{DAMAGE}" in exposure_vector
    assert int(exposure_vector[f"{MAX}_{DAMAGE}"].mean()) == 1363905


def test_max_value_errors(
    exposure_vector_clipped_for_damamge: gpd.GeoDataFrame,
    exposure_cost_table_processed: pd.DataFrame,
    vulnerability_identifiers_df: pd.DataFrame,
):
    # Select kwargs leave no data
    with pytest.raises(
        ValueError,
        match=re.escape(
            "No data found in the vulnerability identifiers for \
these impact types ['affected']"
        ),
    ):
        _ = max_value(
            exposure_data=exposure_vector_clipped_for_damamge,
            exposure_cost_table=exposure_cost_table_processed,
            impact_type="affected",
            vulnerability=vulnerability_identifiers_df,
        )

    df = pd.DataFrame()
    # Exposure cost link table missing columns
    with pytest.raises(
        ValueError,
        match="Cost link table either missing object_type or cost_type",
    ):
        _ = max_value(
            exposure_data=exposure_vector_clipped_for_damamge,
            exposure_cost_table=exposure_cost_table_processed,
            impact_type=DAMAGE,
            vulnerability=vulnerability_identifiers_df,
            exposure_cost_link=df,
        )


def test_max_value_direct(
    exposure_vector_clipped_for_damamge: gpd.GeoDataFrame,
):
    # Call the function
    e = max_value_direct(
        exposure_data=exposure_vector_clipped_for_damamge,
        value=100,
        impact_type="damage",
        per_unit=False,
    )
    # Assert the output
    assert "max_damage" in e.columns
    np.testing.assert_almost_equal(e["max_damage"].mean(), 100, decimal=0)

    # Call the function with subtype
    e = max_value_direct(
        exposure_data=exposure_vector_clipped_for_damamge,
        value=50,
        impact_type="damage",
        impact_subtype="content",
        per_unit=False,
    )
    # Assert the output
    assert "max_damage_content" in e.columns
    np.testing.assert_almost_equal(e["max_damage_content"].mean(), 50, decimal=0)


def test_max_value_direct_unit(
    exposure_vector_clipped_for_damamge: gpd.GeoDataFrame,
):
    # Call the function
    e = max_value_direct(
        exposure_data=exposure_vector_clipped_for_damamge,
        value=100,
        impact_type="damage",
        per_unit=True,
    )
    # Assert the output
    np.testing.assert_almost_equal(e["max_damage"].mean(), 222427, decimal=0)
