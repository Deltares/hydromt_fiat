import pytest
from pydantic import ValidationError

from hydromt_fiat.settings.exposure import ExposureGeometryVariable
from hydromt_fiat.settings.hazard import HazardVariable
from hydromt_fiat.utils import WATER__DEPTH


def test_base_model_f_update():
    # Setup the settings
    variable = HazardVariable(name="foo", type=WATER__DEPTH, rp=10)

    # Call the method with one setting
    variable.update(values={"rp": 50})

    # Assert the state, only the given setting is changed
    assert variable.rp == 50
    assert variable.name == "foo"
    assert variable.type == WATER__DEPTH


def test_base_model_f_update_none():
    # Setup the settings, without a return period
    variable = HazardVariable(name="foo", type=WATER__DEPTH)
    assert variable.rp is None

    # Call the method with a new setting
    variable.update(values={"type": "duration"})

    # Assert the state
    assert variable.type == "duration"
    assert variable.rp is None


def test_base_model_f_update_append():
    # Setup the settings, with a list as one of its fields
    variable = ExposureGeometryVariable(vulnerability="default")
    assert variable.impact_type == ["damage"]

    # Without appending, lists are replaced
    variable.update(values={"impact_type": ["affected"]})
    assert variable.impact_type == ["affected"]

    # Call the method with append, lists are extended
    variable.update(values={"impact_type": ["damage"]}, append=True)

    # Assert the state, other settings are untouched
    assert variable.impact_type == ["affected", "damage"]
    assert variable.vulnerability == "default"

    # Non-list values are replaced, also when appending
    variable.update(
        values={"impact_type": "damage", "vulnerability": "foo"},
        append=True,
    )
    assert variable.impact_type == ["damage"]
    assert variable.vulnerability == "foo"


def test_base_model_f_update_errors():
    # Setup the settings
    variable = HazardVariable(name="foo", type=WATER__DEPTH)

    # Unknown settings are not allowed
    with pytest.raises(ValidationError):
        variable.update(values={"bar": 1})

    # Assert nothing is changed
    assert variable.type == WATER__DEPTH
