"""
Module: me.py

Description:
    The caller's own account.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

from fastapi import APIRouter, Depends, status

from app.api.resources import ResourcesDep
from app.core.errors import problems
from app.core.ratelimit import Group, rate_limit
from app.core.security import CurrentUser
from app.schemas.account import DeleteAccount

router = APIRouter(prefix="/me", tags=["account"], responses=problems(401, 429, 503))


@router.post(
    "/deletion-code",
    summary="Send a code to delete my account",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(rate_limit(Group.DELETION_CODE))],
)
async def send_deletion_code(resources: ResourcesDep, user: CurrentUser) -> None:
    """Email a 6-digit code to the account's address. It works once, for one hour."""
    await resources.account.send_code(user)


@router.delete(
    "",
    summary="Delete my account",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(rate_limit(Group.DELETION))],
    responses=problems(422),
)
async def delete_account(body: DeleteAccount, resources: ResourcesDep, user: CurrentUser) -> None:
    """Delete the account and everything stored for it. This cannot be undone.

    Repeating the request after it has worked also answers 204.
    """
    await resources.account.delete(user, body.code)
