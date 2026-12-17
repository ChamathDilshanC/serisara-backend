"""
Module: test_auth_emails.py

Description:
    The app asks people to type a code. An email that carries a link instead
    would leave them unable to sign in.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
AUTH = tomllib.loads((ROOT / "supabase/config.toml").read_text(encoding="utf-8"))["auth"]


@pytest.mark.parametrize("email", ["confirmation", "magic_link"])
def test_sign_in_emails_carry_a_code_and_no_link(email):
    html = (ROOT / AUTH["email"]["template"][email]["content_path"]).read_text(encoding="utf-8")
    assert "{{ .Token }}" in html
    assert "ConfirmationURL" not in html
    assert "href" not in html


def test_app_may_receive_the_google_redirect():
    assert "serisara://auth" in AUTH["additional_redirect_urls"]
