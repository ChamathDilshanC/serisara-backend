"""
Module: account_deletion.py

Description:
    The public web page for deleting an account without the app, which Google Play
    requires. It never tells whether an email address has an account.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import re
from html import escape
from urllib.parse import parse_qs

from fastapi import APIRouter, BackgroundTasks, Request
from fastapi.responses import HTMLResponse
from pydantic import TypeAdapter, ValidationError

from app.api.pages.render import choose_language, html_page, page_texts
from app.api.resources import Resources, ResourcesDep
from app.core.errors import AppError, RateLimitedError, UnprocessableError
from app.core.ratelimit import Group, client_ip
from app.schemas.account import DeletionCode
from app.schemas.common import Language

PATH = "/account/delete"

# Not part of the API contract, so the pages are not in the OpenAPI document.
router = APIRouter(prefix=PATH, include_in_schema=False)

_EMAIL = re.compile(r"[^@\s]{1,64}@[^@\s]{1,189}")
_CODE: TypeAdapter[str] = TypeAdapter(DeletionCode)
_MAX_FIELDS = 10
_DELETED_ITEMS = ("item_account", "item_trips", "item_places", "item_reviews", "item_usage")


@router.get("", summary="Form for the email address")
async def show_form(request: Request, lang: str | None = None) -> HTMLResponse:
    """Explain what is deleted and ask for the email address."""
    return _email_step(choose_language(request, lang))


@router.post("/code", summary="Send a code")
async def send_code(
    request: Request, resources: ResourcesDep, background: BackgroundTasks
) -> HTMLResponse:
    """Send a code if the address has an account, and ask for it in any case."""
    form = await _read_form(request)
    language = choose_language(request, form.get("lang"))
    email = form.get("email", "").strip()
    if not _EMAIL.fullmatch(email):
        return _email_step(language, error="error_email", status=422)
    try:
        await _limit(Group.DELETION_CODE, request, resources, email)
    except AppError as error:
        return _email_step(language, error=_text_of(error), status=error.status)
    # After the response: sending takes longer than finding no account.
    background.add_task(resources.account.send_code_if_known, email)
    return _code_step(language, email)


@router.post("/confirm", summary="Delete the account")
async def confirm(request: Request, resources: ResourcesDep) -> HTMLResponse:
    """Delete the account of the address if the code is right."""
    form = await _read_form(request)
    language = choose_language(request, form.get("lang"))
    email, code = form.get("email", "").strip(), "".join(form.get("code", "").split())
    if not _EMAIL.fullmatch(email):
        return _email_step(language, error="error_email", status=422)
    if form.get("understood") != "yes":
        return _code_step(language, email, error="error_confirm", status=422)
    try:
        await _limit(Group.DELETION, request, resources, email)
        await resources.account.delete_by_email(email, _parse_code(code))
    except AppError as error:
        return _code_step(language, email, error=_text_of(error), status=error.status)
    text = page_texts("account_deletion")[language]
    body = f"<h1>{escape(text['done_title'])}</h1><p>{escape(text['done_text'])}</p>"
    return _page(language, text["done_title"], body)


async def _read_form(request: Request) -> dict[str, str]:
    """Return the first value of each field. Anything unreadable counts as an empty form."""
    body = (await request.body()).decode("utf-8", "replace")
    try:
        fields = parse_qs(body, max_num_fields=_MAX_FIELDS)
    except ValueError:
        return {}
    return {name: values[0] for name, values in fields.items()}


async def _limit(group: Group, request: Request, resources: Resources, email: str) -> None:
    ip = client_ip(request, behind_vercel=resources.settings.vercel)
    await resources.rate_limiter.check(group, None, ip, email=email)


def _parse_code(code: str) -> str:
    try:
        return _CODE.validate_python(code)
    except ValidationError as error:
        raise UnprocessableError("The code is wrong.", code="invalid_code") from error


def _text_of(error: AppError) -> str:
    if isinstance(error, RateLimitedError):
        return "error_limit"
    return "error_code" if isinstance(error, UnprocessableError) else "error_unavailable"


def _email_step(language: Language, *, error: str | None = None, status: int = 200) -> HTMLResponse:
    text = page_texts("account_deletion")[language]
    items = "".join(f"<li>{escape(text[item])}</li>" for item in _DELETED_ITEMS)
    body = f"""<h1>{escape(text["title"])}</h1>{_alert(text, error)}
<p>{escape(text["intro"])}</p>
<h2>{escape(text["deleted_title"])}</h2><ul>{items}</ul>
<p>{escape(text["final"])}</p>
<form method="post" action="{PATH}/code">
<input type="hidden" name="lang" value="{language}">
<label for="email">{escape(text["email_label"])}</label>
<p class="hint" id="email-hint">{escape(text["email_hint"])}</p>
<input type="email" id="email" name="email" required maxlength="254" autocomplete="email"
 aria-describedby="email-hint{" error" if error else ""}">
<button>{escape(text["send_code"])}</button></form>
<p><a class="step" href="/legal/privacy?lang={language}">{escape(text["privacy"])}</a></p>"""
    return _page(language, _title(text, error), body, status=status, has_switch=True)


def _code_step(
    language: Language, email: str, *, error: str | None = None, status: int = 200
) -> HTMLResponse:
    text = page_texts("account_deletion")[language]
    body = f"""<h1>{escape(text["title"])}</h1>{_alert(text, error)}
<p>{escape(text["code_sent"])}</p><p><strong>{escape(email)}</strong></p>
<form method="post" action="{PATH}/confirm">
<input type="hidden" name="lang" value="{language}">
<input type="hidden" name="email" value="{escape(email)}">
<label for="code">{escape(text["code_label"])}</label>
<p class="hint" id="code-hint">{escape(text["code_hint"])}</p>
<input type="text" id="code" name="code" required inputmode="numeric" maxlength="10"
 autocomplete="one-time-code" aria-describedby="code-hint{" error" if error else ""}">
<label class="check"><input type="checkbox" name="understood" value="yes" required>
<span>{escape(text["understood"])}</span></label>
<button class="danger">{escape(text["delete"])}</button></form>
<p><a class="step" href="{PATH}?lang={language}">{escape(text["restart"])}</a></p>"""
    return _page(language, _title(text, error), body, status=status)


def _alert(text: dict[str, str], error: str | None) -> str:
    return f'<p class="error" id="error" role="alert">{escape(text[error])}</p>' if error else ""


def _title(text: dict[str, str], error: str | None) -> str:
    return f"{text['error']}: {text['title']}" if error else text["title"]


def _page(
    language: Language, title: str, body: str, *, status: int = 200, has_switch: bool = False
) -> HTMLResponse:
    return html_page(
        language,
        title,
        body,
        status=status,
        switch_path=PATH if has_switch else None,
        headers={"Cache-Control": "no-store"},
    )
