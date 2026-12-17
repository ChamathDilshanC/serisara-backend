"""
Module: common.py

Description:
    Building blocks shared by request and response models.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

# Sri Lanka lies within 5.92 to 9.84 N and 79.52 to 81.88 E. The margin of roughly 0.1
# degrees keeps beaches, piers and slightly wrong GPS fixes valid.
Latitude = Annotated[float, Field(ge=5.8, le=10.0, allow_inf_nan=False, examples=[6.9271])]
Longitude = Annotated[float, Field(ge=79.4, le=82.0, allow_inf_nan=False, examples=[79.8612])]
DwellMinutes = Annotated[int, Field(ge=0, le=10_080, description="Planned time at the stop.")]
Language = Literal["en", "si", "ta"]


class RequestModel(BaseModel):
    """Base for request bodies. Unknown fields are errors, so typos do not go unnoticed."""

    model_config = ConfigDict(extra="forbid")


class Coordinate(RequestModel):
    """A point in Sri Lanka in WGS 84 degrees."""

    lat: Latitude
    lng: Longitude
