"""
Module: render.py

Description:
    The shared frame of the public web pages: plain HTML without scripts, images or
    anything loaded from elsewhere, readable on a phone.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import base64
import hashlib
import json
from collections.abc import Mapping
from functools import cache
from html import escape
from pathlib import Path
from typing import get_args

from fastapi import Request
from fastapi.responses import HTMLResponse

from app.schemas.common import Language

LANGUAGES: tuple[Language, ...] = get_args(Language)
_NAMES: dict[Language, str] = {"en": "English", "si": "සිංහල", "ta": "தமிழ்"}
_LANGUAGE_LABEL: dict[Language, str] = {"en": "Language", "si": "භාෂාව", "ta": "மொழி"}

_STYLE = """
:root { color-scheme: light }
body { margin: 0; background: #f5f5f5; color: #1b1b1b;
  font: 1.0625rem/1.6 system-ui, "Noto Sans Sinhala", "Noto Sans Tamil", sans-serif }
main { max-width: 40rem; margin: 0 auto; padding: 1.5rem 1.25rem 3rem; background: #fff;
  overflow-wrap: break-word }
h1 { font-size: 1.75rem; line-height: 1.25 }
h2 { font-size: 1.25rem; line-height: 1.35; margin-top: 2rem }
a { color: #0b5c4a }
nav a, nav strong, a.step { display: inline-block; padding: .75rem 1rem .75rem 0 }
label { display: block; font-weight: 600 }
input[type=email], input[type=text] { box-sizing: border-box; width: 100%; margin: .5rem 0 0;
  padding: .75rem; font: inherit; border: 1px solid #6b6b6b; border-radius: .75rem }
.check { display: flex; gap: .75rem; align-items: flex-start; margin: 1.5rem 0; font-weight: 400 }
.check input { width: 1.5rem; height: 1.5rem; margin: .1rem 0 0; flex: none }
button { width: 100%; min-height: 3rem; margin-top: 1.5rem; padding: .75rem 1rem; font: inherit;
  font-weight: 600; color: #fff; background: #1b1b1b; border: 0; border-radius: 1.5rem }
button.danger { background: #b3261e }
:focus-visible { outline: 3px solid #0b5c4a; outline-offset: 2px }
.hint { margin: .25rem 0 0; color: #595959; font-size: .9375rem }
.error { padding: .75rem 1rem; color: #8c1d18; background: #fdecea; border-radius: .75rem }
.draft { padding: .75rem 1rem; background: #fff4d6; border-radius: .75rem }
table { border-collapse: collapse; display: block; overflow-x: auto }
th, td { padding: .5rem .75rem .5rem 0; text-align: start; vertical-align: top;
  border-bottom: 1px solid #ddd }
"""
_STYLE_HASH = base64.b64encode(hashlib.sha256(_STYLE.encode()).digest()).decode()
_HEADERS = {
    "Content-Security-Policy": (
        f"default-src 'none'; style-src 'sha256-{_STYLE_HASH}'; form-action 'self'; "
        "base-uri 'none'; frame-ancestors 'none'"
    ),
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}


@cache
def page_texts(name: str) -> dict[Language, dict[str, str]]:
    """Return the translated texts of a page, from the JSON file next to this module."""
    path = Path(__file__).with_name(f"{name}.json")
    texts: dict[Language, dict[str, str]] = json.loads(path.read_text(encoding="utf-8"))
    return texts


def choose_language(request: Request, wanted: str | None) -> Language:
    """Return the requested language, else the browser's first one we have, else English."""
    accepted = request.headers.get("accept-language", "").lower().split(",")
    for candidate in (wanted or "", *accepted):
        for language in LANGUAGES:
            if candidate.strip()[:2] == language:
                return language
    return "en"


def html_page(
    language: Language,
    title: str,
    body: str,
    *,
    status: int = 200,
    switch_path: str | None = None,
    headers: Mapping[str, str] | None = None,
) -> HTMLResponse:
    """Wrap a body in the page frame.

    Args:
        language: Language of the content.
        title: Plain text, escaped here.
        body: HTML. The caller escapes everything in it that is not its own markup.
        status: HTTP status.
        switch_path: Where the links to the other languages lead. No links if None.
        headers: Extra response headers.
    """
    switcher = ""
    if switch_path:
        links = [
            f'<strong lang="{code}" aria-current="true">{name}</strong>'
            if code == language
            else f'<a lang="{code}" hreflang="{code}" href="{switch_path}?lang={code}">{name}</a>'
            for code, name in _NAMES.items()
        ]
        switcher = f'<nav aria-label="{_LANGUAGE_LABEL[language]}">{"".join(links)}</nav>'
    content = (
        f'<!doctype html><html lang="{language}"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{escape(title)}</title><style>{_STYLE}</style></head>"
        f"<body><main>{switcher}{body}</main></body></html>"
    )
    return HTMLResponse(content, status_code=status, headers={**_HEADERS, **(headers or {})})
