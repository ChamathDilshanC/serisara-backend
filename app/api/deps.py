"""
Module: deps.py

Description:
    Dependencies shared by routers.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request, Response

from app.api.resources import ResourcesDep
from app.core.security import CurrentUser
from app.services.usage import UsageRecorder


async def usage_recorder(
    request: Request, user: CurrentUser, resources: ResourcesDep
) -> AsyncIterator[UsageRecorder]:
    """Provide a recorder that is written after the response has been sent.

    The code after ``yield`` also runs when the endpoint fails, so a call that Google
    billed is counted even if a later step raised an error.
    """
    recorder = UsageRecorder(user.id, request.scope["endpoint"].__name__)
    try:
        yield recorder
    finally:
        await recorder.flush(resources.db)


def no_store(response: Response) -> None:
    """Tell clients and proxies not to keep content from Google, as its terms require."""
    response.headers["Cache-Control"] = "no-store"


UsageDep = Annotated[UsageRecorder, Depends(usage_recorder)]
