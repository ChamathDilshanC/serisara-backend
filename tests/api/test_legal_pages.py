"""
Module: test_legal_pages.py

Description:
    Tests of the public pages with the terms of use and the privacy policy, and of their
    texts in all languages.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-21
"""

import re
from collections.abc import Iterator
from typing import get_args

import httpx
import pytest

from app.api.pages import legal
from app.api.pages.legal import Document, LegalDetails, read_details, read_source
from app.api.pages.render import LANGUAGES
from app.core.config import Settings
from app.schemas.common import Language

DOCUMENTS: tuple[Document, ...] = get_args(Document)
PLACEHOLDERS = {"LEGAL_NAME", "CONTACT_EMAIL", "COUNTRY_OF_RESIDENCE", "EFFECTIVE_DATE"}
LINKS: dict[Document, tuple[str, ...]] = {
    "terms": (
        "https://www.geoapify.com/",
        "https://www.openstreetmap.org/copyright",
        "https://maps.google.com/help/terms_maps/",
        "https://policies.google.com/privacy",
    ),
    "privacy": (
        "https://www.geoapify.com/privacy-policy/",
        "https://www.met.no/en/About-us/privacy",
        "https://www.apple.com/legal/privacy/",
        "https://policies.google.com/privacy",
    ),
}
SERVICES = (
    "Geoapify",
    "MET Norway",
    "Google Maps",
    "Waze",
    "Apple Maps",
    "Supabase",
    "Vercel",
    "Upstash",
    "Sentry",
    "PostHog",
)

every_page = pytest.mark.parametrize(
    ("document", "language"), [(name, code) for name in DOCUMENTS for code in LANGUAGES]
)


@pytest.fixture
def details(monkeypatch: pytest.MonkeyPatch) -> Iterator[dict[str, str | None]]:
    """Let a test fill in the owner's details. The English pages count as reviewed."""
    values: dict[str, str | None] = dict.fromkeys(PLACEHOLDERS)
    reviewed: dict[Language, bool] = {"en": True, "si": False, "ta": False}
    changed = LegalDetails(values=values, is_reviewed=reviewed)
    monkeypatch.setattr(legal, "read_details", lambda: changed)
    legal._render.cache_clear()
    yield changed.values
    legal._render.cache_clear()


@every_page
async def test_page_is_complete(
    client: httpx.AsyncClient, document: Document, language: Language
) -> None:
    response = await client.get(f"/legal/{document}", params={"lang": language})
    page = response.text
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert response.headers["cache-control"] == "public, max-age=300"
    assert f'<html lang="{language}">' in page
    assert page.count("<h1>") == 1
    assert page.count('hreflang="') == 2
    assert f'href="/account/delete?lang={language}"' in page
    other = "privacy" if document == "terms" else "terms"
    assert f'href="/legal/{other}?lang={language}"' in page
    for link in LINKS[document]:
        assert f'href="{link}"' in page
    # Nothing is loaded from elsewhere, and nothing runs.
    assert "<script" not in page
    assert "src=" not in page
    # No Markdown is left over.
    assert "](" not in page
    assert "**" not in page
    assert "| ---" not in page


@every_page
async def test_open_details_and_drafts_are_visible(
    client: httpx.AsyncClient, document: Document, language: Language
) -> None:
    page = (await client.get(f"/legal/{document}", params={"lang": language})).text
    details = read_details()
    assert ('class="draft"' in page) is not details.is_reviewed[language]
    shown = set(re.findall(r"&lt;([A-Z_]+)&gt;", page))
    assert shown == {name for name, value in details.values.items() if not value}


async def test_language_of_the_browser_is_used(client: httpx.AsyncClient) -> None:
    response = await client.get("/legal/terms", headers={"Accept-Language": "ta-LK,en;q=0.5"})
    assert '<html lang="ta">' in response.text
    assert "Accept-Language" in response.headers["vary"]


async def test_details_are_filled_in_and_escaped(
    client: httpx.AsyncClient, details: dict[str, str | None]
) -> None:
    details["LEGAL_NAME"] = "Nimal & <b>Sons</b>"
    page = (await client.get("/legal/privacy?lang=en")).text
    assert "Nimal &amp; &lt;b&gt;Sons&lt;/b&gt;" in page
    assert "LEGAL_NAME" not in page
    assert "&lt;CONTACT_EMAIL&gt;" in page
    assert 'class="draft"' not in page
    assert 'class="draft"' in (await client.get("/legal/privacy?lang=si")).text


def test_details_list_exactly_the_placeholders_of_the_texts() -> None:
    assert set(read_details().values) == PLACEHOLDERS
    assert set(read_details().is_reviewed) == set(LANGUAGES)


def test_reviewed_texts_have_no_open_details() -> None:
    """Guards the last step of the owner: marking a page as reviewed."""
    if any(read_details().is_reviewed.values()):
        assert all(read_details().values.values())


@pytest.mark.parametrize("document", DOCUMENTS)
def test_translations_have_the_structure_of_the_english_text(document: Document) -> None:
    def structure(language: Language) -> list[str]:
        source = read_source(document, language)
        kinds = [re.match(r"#+|-|\|", line) for line in source.splitlines() if line]
        return [kind[0] if kind else "text" for kind in kinds]

    def links(language: Language) -> list[str]:
        return re.findall(r"\]\(([^)]+)\)", read_source(document, language))

    for language in LANGUAGES:
        assert structure(language) == structure("en")
        assert sorted(links(language)) == sorted(links("en"))


def test_privacy_policy_names_every_service() -> None:
    for language in LANGUAGES:
        text = read_source("privacy", language)
        for service in SERVICES:
            assert service in text


def test_privacy_policy_gives_the_lifetimes_of_the_caches(settings: Settings) -> None:
    """If a lifetime changes, the policy must change first, in all languages."""
    days = (settings.cache_ttl_suggestions_s / 86_400, settings.cache_ttl_place_details_s / 86_400)
    assert days == (7, 30)
    assert settings.cache_ttl_routes_s == 24 * 3600
    assert settings.cache_max_age_weather_s == 12 * 3600
    assert settings.cache_ttl_explore_s == 30 * 86_400
    for language in LANGUAGES:
        kept = [line for line in read_source("privacy", language).splitlines() if line[:2] == "| "]
        assert any("Geoapify" in line and "7" in line and "30" in line for line in kept)
        assert any("24" in line and "Geoapify" not in line for line in kept)
        assert any("12" in line for line in kept)
