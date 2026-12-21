"""
Module: weather.py

Description:
    Weather at a point and along a trip. Works without sign-in.

Author: ChamathDilshanC
Created: 2026-12-21
Last Modified: 2026-12-21
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.deps import no_store
from app.api.resources import ResourcesDep
from app.core.errors import problems
from app.core.ratelimit import Group, rate_limit
from app.schemas.common import Latitude, Longitude
from app.schemas.weather import Weather, WeatherSummariesRequest, WeatherSummariesResponse

router = APIRouter(prefix="/weather", tags=["weather"], responses=problems(422, 429))


@router.get(
    "",
    summary="Read the weather at a point",
    dependencies=[Depends(rate_limit(Group.WEATHER)), Depends(no_store)],
    responses=problems(503),
)
async def weather(
    resources: ResourcesDep,
    lat: Annotated[Latitude, Query()],
    lng: Annotated[Longitude, Query()],
) -> Weather:
    """Return the weather now, for the next 24 hours and for 7 days.

    If there is no forecast, the answer is 503 ``weather_unavailable``. Show the rest of the
    screen without it.
    """
    return await resources.weather.weather(lat, lng)


@router.post(
    "/summaries",
    summary="Read the weather at several points",
    dependencies=[Depends(rate_limit(Group.WEATHER_SUMMARIES)), Depends(no_store)],
)
async def weather_summaries(
    body: WeatherSummariesRequest, resources: ResourcesDep
) -> WeatherSummariesResponse:
    """Return a short forecast for up to 20 points, each now or at its own time.

    Changes nothing. It is a POST so that the points are in the body and not in an address.
    """
    return WeatherSummariesResponse(summaries=await resources.weather.summaries(body.points))
