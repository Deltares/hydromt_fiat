"""Settings for the variables of the input datasets."""

from pydantic import (
    ConfigDict,
    Field,
)

from hydromt_fiat.settings.base import BaseModelF

__all__ = ["GridVariable", "Variable"]


class Variable(BaseModelF):
    """Base settings for a variable of an input dataset."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(
        default=...,
        description="Name of the variable in the dataset.",
    )


class GridVariable(Variable):
    """Base settings for a grid variable (layer) of an input dataset."""

    nodata: float | None = Field(
        default=None, description="Nodata value of the variable, if not set in the file"
    )

    reduce: str | dict[str, str | int] | None = Field(
        default=None,
        description="How to reduce the non-spatial dimensions (e.g. time) of the \
variable: a reducer ('max', 'min', 'mean', 'sum' or 'median') for all of them, or \
a reducer or an index per dimension.",
    )
