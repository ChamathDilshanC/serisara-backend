"""
Module: test_docs.py

Description:
    Keeps documentation in step with the code: the endpoint table must match
    the OpenAPI document, every setting must be in .env.example, and relative
    links must resolve.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import re
from pathlib import Path

from app.core.config import Settings

ROOT = Path(__file__).resolve().parents[2]
ROW = re.compile(r"^\| (GET|POST|PUT|PATCH|DELETE) \| `([^`]+)` \|.*\| (\w+) \|$", re.MULTILINE)


def _anonymous(path: str) -> str:
    """Drop parameter names, which are free to differ in prose."""
    return re.sub(r"\{[^}]*\}", "{}", path)


def test_endpoint_table_matches_openapi(app):
    spec = (ROOT / "docs/API_SPEC.md").read_text(encoding="utf-8")
    documented = {
        (method, _anonymous(path))
        for method, path, status in ROW.findall(spec)
        if status == "Implemented"
    }
    actual = {
        (method.upper(), _anonymous(path))
        for path, operations in app.openapi()["paths"].items()
        for method in operations
    }
    assert documented == actual


def test_env_example_lists_every_setting():
    example = (ROOT / ".env.example").read_text(encoding="utf-8")
    listed = {name.lower() for name in re.findall(r"^#? ?([A-Z_]+)=", example, re.MULTILINE)}
    # VERCEL is set by the platform, never by hand.
    assert set(Settings.model_fields) - {"vercel"} <= listed


def test_relative_links_resolve():
    broken = []
    for page in [*ROOT.glob("*.md"), *ROOT.glob("docs/**/*.md")]:
        for target in re.findall(r"\]\(([^)\s]+)\)", page.read_text(encoding="utf-8")):
            path = target.split("#")[0]
            if path and not re.match(r"[a-z]+:", target) and not (page.parent / path).exists():
                broken.append(f"{page.name}: {target}")
    assert broken == []
