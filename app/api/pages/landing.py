"""
Module: landing.py

Description:
    The page at the root of the service. It explains what Serisara is and how its parts
    work together. The page is built once per process and then cached by Vercel, so it
    costs the API nothing. Only its status is live: the browser asks for it.

    It names products and purposes, never addresses, settings or the paths of the API.

Author: ChamathDilshanC
Created: 2026-12-21
Last Modified: 2026-12-21
"""

import base64
import hashlib
import re
from functools import cache
from pathlib import Path
from string import Template

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app.core.config import Settings

# Not part of the API contract, so the page is not in the OpenAPI document.
router = APIRouter(include_in_schema=False)

_FOLDER = Path(__file__).parent
_ENVIRONMENTS = {
    "dev": "development",
    "test": "the test environment",
    "staging": "staging",
    "production": "production",
}
_DOCS_LINK = '<a href="/docs">API documentation</a>'
_DOCS_NOTE = 'Every endpoint is described in the <a href="/docs">interactive documentation</a>.'
_NO_DOCS_NOTE = "The API serves the Serisara app. Its documentation is not public here."


@router.get("/")
async def show_landing(request: Request) -> HTMLResponse:
    """Show what this service is."""
    settings: Settings = request.app.state.settings
    page, policy = _build(_ENVIRONMENTS[settings.env], settings.are_api_docs_public)
    return HTMLResponse(
        page,
        headers={
            # A deployment empties the cache of Vercel, so a day there is safe.
            "Cache-Control": "public, max-age=300, s-maxage=86400",
            "Content-Security-Policy": policy,
            "Referrer-Policy": "no-referrer",
            "X-Content-Type-Options": "nosniff",
        },
    )


@cache
def _build(environment: str, has_docs: bool) -> tuple[str, str]:
    """Return the page and its content security policy."""
    font = base64.b64encode((_FOLDER / "company.woff2").read_bytes()).decode()
    page = Template((_FOLDER / "landing.html").read_text(encoding="utf-8")).substitute(
        font=font,
        environment=environment,
        docs=_DOCS_LINK if has_docs else "",
        docs_note=_DOCS_NOTE if has_docs else _NO_DOCS_NOTE,
    )
    policy = (
        f"default-src 'none'; style-src '{_hash(page, 'style')}'; "
        f"script-src '{_hash(page, 'script')}'; font-src data:; img-src data:; "
        "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    )
    return page, policy


def _hash(page: str, tag: str) -> str:
    """Return the hash that allows the only element of this kind in the page."""
    (content,) = re.findall(f"<{tag}>(.*?)</{tag}>", page, re.DOTALL)
    return f"sha256-{base64.b64encode(hashlib.sha256(content.encode()).digest()).decode()}"
