"""
Module: account.py

Description:
    Request models for account deletion.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

DeletionCode = Annotated[str, Field(pattern=r"^[0-9]{6}$", examples=["123456"])]


class DeleteAccount(BaseModel):
    """Proof that the caller can read the account's email."""

    model_config = ConfigDict(extra="forbid")

    code: DeletionCode
