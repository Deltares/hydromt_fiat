"""Bit of a basemodel template."""

from typing import Any

from pydantic import BaseModel


class BaseModelF(BaseModel):
    """Flexible update BaseModel."""

    def update(self, values: dict[str, Any], append: bool = False):
        """Update the settings with new ones."""
        current = self.model_dump(exclude_none=True)
        for key, value in values.items():
            if (
                key in current
                and isinstance(current[key], list)
                and isinstance(value, list)
                and append
            ):
                current[key] += value
                continue
            current[key] = value

        updated = self.model_validate(current)
        self.__dict__.update(updated)
