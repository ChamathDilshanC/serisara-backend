"""
Module: legal.py

Description:
    Serves the terms of use and the privacy policy as web pages. The texts are the
    Markdown files in the legal folder. A page says that it is a draft until the owner
    marks its language as reviewed in legal/details.json.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import re
from functools import cache
from html import escape
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from app.api.pages.render import choose_language, html_page, page_texts
from app.schemas.common import Language

Document = Literal["terms", "privacy"]

# Not part of the API contract, so the pages are not in the OpenAPI document.
router = APIRouter(prefix="/legal", include_in_schema=False)

_FOLDER = Path(__file__).parents[3] / "legal"
_PLACEHOLDER = re.compile(r"<([A-Z_]+)>")
_LINKS = {"terms": "/legal/terms", "privacy": "/legal/privacy", "deletion": "/account/delete"}
_HEADERS = {"Cache-Control": "public, max-age=300", "Vary": "Accept-Language"}


class LegalDetails(BaseModel, extra="forbid"):
    """What only the owner knows, from ``legal/details.json``."""

    values: dict[str, str | None]
    is_reviewed: dict[Language, bool]


@router.get("/terms", summary="Terms of use")
async def show_terms(request: Request, lang: str | None = None) -> HTMLResponse:
    """Show the terms of use."""
    return _show("terms", choose_language(request, lang))


@router.get("/privacy", summary="Privacy policy")
async def show_privacy(request: Request, lang: str | None = None) -> HTMLResponse:
    """Show the privacy policy."""
    return _show("privacy", choose_language(request, lang))


def _show(document: Document, language: Language) -> HTMLResponse:
    title, content = _render(document, language)
    text = page_texts("legal")[language]
    is_reviewed = read_details().is_reviewed[language]
    draft = "" if is_reviewed else f'<p class="draft">{escape(text["draft"])}</p>'
    links = "".join(
        f'<a class="step" href="{path}?lang={language}">{escape(text[f"other_{name}"])}</a><br>'
        for name, path in _LINKS.items()
        if name != document
    )
    body = f"{draft}{content}<hr><p>{links}</p>"
    return html_page(language, title, body, switch_path=_LINKS[document], headers=_HEADERS)


@cache
def read_details() -> LegalDetails:
    """Return the owner's details. They change only with a deployment."""
    return LegalDetails.model_validate_json((_FOLDER / "details.json").read_bytes())


def read_source(document: Document, language: Language) -> str:
    """Return the Markdown text with the owner's details filled in.

    A placeholder without a value stays visible, so that nobody overlooks it.
    """
    suffix = "" if language == "en" else f".{language}"
    source = (_FOLDER / f"{document}{suffix}.md").read_text(encoding="utf-8")
    values = read_details().values
    return _PLACEHOLDER.sub(lambda found: values[found[1]] or found[0], source)


@cache
def _render(document: Document, language: Language) -> tuple[str, str]:
    """Return the title and the HTML of a document."""
    # Only these two pages need the library, so it does not slow down the start of the API.
    from markdown_it import MarkdownIt

    source = read_source(document, language).replace("](/account/delete)", _deletion(language))
    # Raw HTML is shown as text, which also keeps placeholders visible.
    content: str = MarkdownIt("commonmark", {"html": False}).enable("table").render(source)
    # A wide table scrolls sideways on a phone, so it must be reachable with the keyboard.
    content = content.replace("<table>", '<table tabindex="0">')
    return source.splitlines()[0].removeprefix("# "), content


def _deletion(language: Language) -> str:
    """Keep the language when people go on to the page that deletes their account."""
    return f"]({_LINKS['deletion']}?lang={language})"
