"""
Module: test_account_deletion.py

Description:
    Account deletion against the real tables: nothing of the user is left anywhere, other
    users keep everything, and neither the API nor the web page gives anything away.
    Supabase Auth and Storage are replaced at the HTTP level and act on the same database.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-21
"""

import itertools
import json
import re
import uuid

import httpx
import pytest
import respx

from tests.geoapify import COLOMBO, ROUTING_URL, answer, geoapify_route
from tests.tokens import SignedIn

AUTH = "https://project.supabase.test/auth/v1"
FILES = "https://project.supabase.test/storage/v1/object/user-uploads"
CODE = "246810"
WEB_IP = "127.0.0.1"
_NUMBERS = itertools.count()


class FakeSupabase:
    """Supabase Auth and Storage with their effects on the sandbox database."""

    def __init__(self, sandbox, mock) -> None:
        self._sql = sandbox.connection
        self.codes: dict[str, str] = {}
        self.sent: list[str] = []
        self.calls: list[str] = []
        self.otp = mock.post(f"{AUTH}/otp").mock(side_effect=self._otp)
        self.verify = mock.post(f"{AUTH}/verify").mock(side_effect=self._verify)
        self.users = mock.delete(url__startswith=f"{AUTH}/admin/users/").mock(
            side_effect=self._delete_user
        )
        self.files = mock.delete(FILES).mock(side_effect=self._delete_files)

    async def _otp(self, request):
        body = json.loads(request.content)
        assert body["create_user"] is False  # must never create an account
        known = await self._sql.fetchval(
            "select id from auth.users where email = $1", body["email"]
        )
        if known is None:
            return _auth_error(422, "otp_disabled")
        self.codes[body["email"]] = CODE
        self.sent.append(body["email"])
        return httpx.Response(200, json={})

    async def _verify(self, request):
        body = json.loads(request.content)
        if self.codes.get(body["email"]) != body["token"]:
            return _auth_error(403, "otp_expired")
        del self.codes[body["email"]]
        user_id = await self._sql.fetchval(
            "select id from auth.users where email = $1", body["email"]
        )
        await self._audit({"action": "login", "actor_id": str(user_id), "actor_username": "x@y"})
        return httpx.Response(200, json={"access_token": "t", "user": {"id": str(user_id)}})

    async def _delete_user(self, request):
        self.calls.append("user")
        user_id = request.url.path.rsplit("/", 1)[1]
        email = await self._sql.fetchval(
            "delete from auth.users where id = $1 returning email", uuid.UUID(user_id)
        )
        if email is None:
            return _auth_error(404, "user_not_found")
        traits = {"user_id": user_id, "user_email": email}
        await self._audit(
            {"action": "user_deleted", "actor_id": str(uuid.UUID(int=0))} | {"traits": traits}
        )
        return httpx.Response(200, json={})

    async def _delete_files(self, request):
        self.calls.append("files")
        names = json.loads(request.content)["prefixes"]
        await self._sql.execute("set local storage.allow_delete_query = 'true'")
        await self._sql.execute(
            "delete from storage.objects where bucket_id = 'user-uploads' and name = any($1)", names
        )
        return httpx.Response(200, json=[])

    async def _audit(self, payload):
        await self._sql.execute(
            "insert into auth.audit_log_entries (id, payload, created_at) values ($1, $2, now())",
            uuid.uuid4(),
            json.dumps(payload),
        )


def _auth_error(status, code):
    return httpx.Response(status, json={"code": status, "error_code": code, "msg": "x"})


@pytest.fixture
def supabase(sandbox):
    with respx.mock(assert_all_called=False) as mock:
        mock.get(ROUTING_URL).mock(return_value=answer(geoapify_route()))
        yield FakeSupabase(sandbox, mock)


@pytest.fixture
async def place(sandbox):
    return await sandbox.add_place()


async def _fill(api, sandbox, person, place):
    """Give a person at least one row in every table that can hold something of theirs."""
    body = {"title": "Trip", "stops": [{"label": "Home", **COLOMBO}]}
    headers = person.headers | {"Idempotency-Key": f"key-{person.user_id}"}
    assert (await api.post("/v1/trips", json=body, headers=headers)).status_code == 201
    # Another destination each time: a cached route costs nothing and leaves no usage row.
    route = {"origin": COLOMBO, "destination": {"lat": 7 + next(_NUMBERS) / 1000, "lng": 80.63}}
    routed = await api.post("/v1/routes/compute", json=route, headers=person.headers)
    assert routed.status_code == 200
    review = await api.post(
        f"/v1/places/{place}/reviews", json={"rating": 4}, headers=person.headers
    )
    assert review.status_code == 201
    sql = sandbox.connection
    await sql.execute("insert into public.favorites values ($1, $2)", person.user_id, place)
    await sql.execute(
        "insert into public.place_tips (place_id, user_id, body) values ($1, $2, 'Tip')",
        place,
        person.user_id,
    )
    for name, owner_id in ((f"{person.user_id}/a.jpg", None), ("b.jpg", str(person.user_id))):
        await sql.execute(
            "insert into storage.objects (bucket_id, name, owner_id) "
            "values ('user-uploads', $1 || $2, $3)",
            name,
            "" if owner_id is None else f"-{place}-{person.user_id.hex[:4]}",
            owner_id,
        )


async def _rows_about(sandbox, user_id) -> dict[str, int]:
    """Count the rows in every table of the app, sign-in and storage that mention a user."""
    tables = await sandbox.connection.fetch(
        "select schemaname as s, tablename as t from pg_tables "
        "where schemaname in ('public', 'auth', 'storage')"
    )
    found = {}
    for table in tables:
        name = f'{table["s"]}."{table["t"]}"'
        count = await sandbox.connection.fetchval(
            f"select count(*) from {name} r where strpos(to_jsonb(r)::text, $1) > 0",  # noqa: S608
            str(user_id),
        )
        if count:
            found[name.replace('"', "")] = count
    return found


async def _totals(sandbox, user_id):
    sql = sandbox.connection
    return {
        "trips": await sql.fetchval(
            "select count(*) from public.trips where user_id = $1", user_id
        ),
        "stops": await sql.fetchval(
            "select count(*) from public.trip_stops s join public.trips t on t.id = s.trip_id "
            "where t.user_id = $1",
            user_id,
        ),
        **{
            table: await sql.fetchval(
                f"select count(*) from public.{table} where user_id = $1",  # noqa: S608
                user_id,
            )
            for table in ("favorites", "reviews", "place_tips", "api_usage")
        },
    }


async def _request_code(api, person):
    return await api.post("/v1/me/deletion-code", headers=person.headers)


async def _delete(api, person, code=CODE):
    return await api.request("DELETE", "/v1/me", json={"code": code}, headers=person.headers)


def _email(person):
    return f"{person.user_id}@example.test"


async def test_everything_of_the_user_is_gone_and_others_keep_theirs(
    api, sandbox, owner, signer, supabase, place, redis, caplog
):
    other = SignedIn(signer, await sandbox.add_user())
    for person in (owner, other):
        await _fill(api, sandbox, person, place)
    before = await _rows_about(sandbox, owner.user_id)
    # Proves that the scan sees every table the deletion has to clear.
    assert {
        "auth.users",
        "public.profiles",
        "public.trips",
        "public.favorites",
        "public.reviews",
        "public.place_tips",
        "public.api_usage",
        "storage.objects",
    } <= set(before)
    others_before = await _rows_about(sandbox, other.user_id), await _totals(sandbox, other.user_id)
    assert any(key.startswith("cache:v1:idempotency:") for key in redis.data)
    caplog.clear()

    assert (await _request_code(api, owner)).status_code == 204
    assert supabase.sent == [_email(owner)]
    response = await _delete(api, owner)
    assert (response.status_code, response.content) == (204, b"")

    assert await _rows_about(sandbox, owner.user_id) == {}
    assert await _rows_about(sandbox, _email(owner)) == {}
    assert set((await _totals(sandbox, owner.user_id)).values()) == {0}
    assert supabase.calls == ["files", "user"]  # the account goes last, so a failure can repeat
    assert not [key for key in redis.data if str(owner.user_id) in key]

    assert others_before == (
        await _rows_about(sandbox, other.user_id),
        await _totals(sandbox, other.user_id),
    )
    assert [key for key in redis.data if str(other.user_id) in key]
    # The other person's idempotency record is the only one left.
    assert sum(key.startswith("cache:v1:idempotency:") for key in redis.data) == 1

    events = [record.msg for record in caplog.records if isinstance(record.msg, dict)]
    (event,) = [item for item in events if item["event"] == "account_deleted"]
    assert set(event) == {"event", "level", "timestamp", "request_id"}
    logged = json.dumps(events, default=str)
    assert str(owner.user_id) not in logged
    assert "example.test" not in logged


async def test_deleting_again_answers_the_same(api, sandbox, owner, supabase):
    await _request_code(api, owner)
    assert (await _delete(api, owner)).status_code == 204
    # Any code will do: there is nothing left to protect.
    assert (await _delete(api, owner, "000000")).status_code == 204
    assert supabase.users.call_count == 1
    gone = await _request_code(api, owner)
    assert (gone.status_code, gone.json()["type"]) == (401, "unauthorized")
    assert len(supabase.sent) == 1


@pytest.mark.parametrize("code", ["000000", CODE])
async def test_wrong_or_used_code_deletes_nothing(api, sandbox, owner, supabase, place, code):
    await _fill(api, sandbox, owner, place)
    await _request_code(api, owner)
    supabase.codes.clear() if code == CODE else None
    before = await _rows_about(sandbox, owner.user_id)
    response = await _delete(api, owner, code)
    assert (response.status_code, response.json()["type"]) == (422, "invalid_code")
    assert await _rows_about(sandbox, owner.user_id) == before
    assert supabase.calls == []


async def test_a_code_of_someone_else_is_refused(api, sandbox, owner, signer, supabase):
    other = await sandbox.add_user()
    await _request_code(api, owner)
    supabase.verify.side_effect = lambda _: httpx.Response(200, json={"user": {"id": str(other)}})
    assert (await _delete(api, owner)).json()["type"] == "invalid_code"
    assert await _rows_about(sandbox, other)


@pytest.mark.parametrize("body", [{}, {"code": "12345"}, {"code": "abcdef"}, {"code": 123456}])
async def test_malformed_code(api, owner, supabase, body):
    response = await api.request("DELETE", "/v1/me", json=body, headers=owner.headers)
    assert (response.status_code, response.json()["type"]) == (422, "validation_error")
    assert not supabase.verify.called


async def test_sign_in_is_required(api, supabase):
    assert (await api.post("/v1/me/deletion-code")).status_code == 401
    assert (await api.request("DELETE", "/v1/me", json={"code": CODE})).status_code == 401
    assert supabase.otp.call_count == supabase.verify.call_count == 0


async def test_limits_for_codes_and_tries(api, owner, supabase):
    assert [(await _request_code(api, owner)).status_code for _ in range(4)] == [204] * 3 + [429]
    tries = [(await _delete(api, owner, "000000")).status_code for _ in range(6)]
    assert tries == [422] * 5 + [429]
    assert (supabase.otp.call_count, supabase.verify.call_count) == (3, 5)


async def test_no_tries_while_limits_cannot_be_checked(api, owner, supabase, redis):
    redis.error = httpx.ConnectError("down")
    for response in (await _request_code(api, owner), await _delete(api, owner)):
        assert (response.status_code, response.json()["type"]) == (503, "rate_limiter_unavailable")
    assert supabase.otp.call_count == supabase.verify.call_count == 0


@pytest.mark.parametrize(
    ("failure", "status", "code"),
    [
        (_auth_error(429, "over_email_send_rate_limit"), 429, "rate_limited"),
        (_auth_error(401, "bad_jwt"), 503, "auth_unavailable"),
        (httpx.Response(502, text="<html>"), 503, "auth_unavailable"),
        (httpx.ReadTimeout("x"), 503, "auth_unavailable"),
    ],
)
async def test_failures_of_supabase_auth(api, sandbox, owner, supabase, failure, status, code):
    supabase.otp.side_effect = [failure]
    supabase.verify.side_effect = [failure]
    for response in (await _request_code(api, owner), await _delete(api, owner)):
        assert (response.status_code, response.json()["type"]) == (status, code)
    assert await _rows_about(sandbox, owner.user_id)


async def test_unusable_answer_to_a_code(api, owner, supabase):
    supabase.verify.side_effect = [httpx.Response(200, json={})]
    assert (await _delete(api, owner)).json()["type"] == "auth_unavailable"


async def test_files_that_cannot_be_deleted_stop_the_deletion(api, sandbox, owner, supabase, place):
    await _fill(api, sandbox, owner, place)
    for failure in (httpx.Response(500), None):  # None: answers well, but deletes nothing
        await _request_code(api, owner)
        supabase.files.side_effect = [failure] if failure else lambda _: httpx.Response(200)
        assert (await _delete(api, owner)).status_code == 503
    assert (await _totals(sandbox, owner.user_id))["trips"] == 1
    assert not supabase.users.called


async def test_removing_the_user_is_tried_twice(api, sandbox, owner, supabase):
    await _request_code(api, owner)
    remove = supabase.users.side_effect
    supabase.users.side_effect = [httpx.ReadTimeout("x"), _auth_error(404, "user_not_found")]
    assert (await _delete(api, owner)).status_code == 204

    # Twice in vain: the account still exists, so a new code can finish the work.
    await _request_code(api, owner)
    supabase.users.side_effect = [httpx.Response(500), httpx.Response(500)]
    assert (await _delete(api, owner)).json()["type"] == "auth_unavailable"
    await _request_code(api, owner)
    supabase.users.side_effect = remove
    assert (await _delete(api, owner)).status_code == 204
    assert await _rows_about(sandbox, owner.user_id) == {}


async def test_counters_stay_only_if_redis_fails_at_the_end(api, sandbox, owner, supabase, redis):
    await _request_code(api, owner)
    remove = supabase.users.side_effect

    async def remove_and_break_redis(request):
        redis.error = httpx.ConnectError("down")
        return await remove(request)

    supabase.users.side_effect = remove_and_break_redis
    assert (await _delete(api, owner)).status_code == 204
    assert await _rows_about(sandbox, owner.user_id) == {}


# The web page


async def _web_code(api, email, **fields):
    return await api.post("/account/delete/code", data={"email": email, "lang": "en"} | fields)


async def _web_confirm(api, email, code=CODE, **fields):
    data = {"email": email, "code": code, "understood": "yes", "lang": "en"} | fields
    return await api.post("/account/delete/confirm", data=data)


@pytest.mark.parametrize(
    ("query", "accept", "language"),
    [
        ("", "", "en"),
        ("?lang=si", "ta", "si"),
        ("", "de-DE,ta-LK;q=0.8,en", "ta"),
        ("?lang=xx", "", "en"),
    ],
)
async def test_web_page_in_three_languages(api, query, accept, language):
    page = await api.get(f"/account/delete{query}", headers={"Accept-Language": accept})
    assert page.status_code == 200
    assert f'<html lang="{language}">' in page.text
    assert "Serisara" in page.text
    assert '<label for="email">' in page.text
    policy = page.headers["Content-Security-Policy"]
    assert policy.startswith("default-src 'none'")
    assert "<script" not in page.text
    assert page.headers["Cache-Control"] == "no-store"


async def test_web_page_deletes_the_account(api, sandbox, owner, supabase, place, redis):
    await _fill(api, sandbox, owner, place)
    email = _email(owner)
    asked = await _web_code(api, f" {email} ")
    assert 'autocomplete="one-time-code"' in asked.text
    assert supabase.sent == [email]
    done = await _web_confirm(api, email, " 246 810 ")
    assert (done.status_code, "Your account is deleted" in done.text) == (200, True)
    assert await _rows_about(sandbox, owner.user_id) == {}
    assert await _rows_about(sandbox, email) == {}
    # Only the counters of the IP address are left.
    assert {key.split(":")[2] for key in redis.data if key.startswith("rl:deletion")} == {WEB_IP}


async def test_web_page_never_tells_whether_an_account_exists(api, sandbox, owner, supabase):
    def neutral(response, email):
        return (
            response.status_code,
            response.text.replace(email, "@"),
            dict(response.headers) | {"x-request-id": "", "content-length": ""},
        )

    known, unknown = _email(owner), f"{uuid.uuid4()}@example.test"
    for step in (_web_code, _web_confirm):
        wrong = {} if step is _web_code else {"code": "000000"}
        answers = [neutral(await step(api, email, **wrong), email) for email in (known, unknown)]
        assert answers[0] == answers[1]
    for _ in range(3):
        answers = [neutral(await _web_code(api, email), email) for email in (known, unknown)]
        assert answers[0] == answers[1]
    assert answers[0][0] == 429
    assert supabase.sent == [known] * 3


async def test_failed_email_looks_like_a_sent_one(api, owner, supabase, caplog):
    supabase.otp.side_effect = [httpx.Response(500)]
    page = await _web_code(api, _email(owner))
    assert (page.status_code, "If this address has" in page.text) == (200, True)
    events = [record.msg for record in caplog.records if isinstance(record.msg, dict)]
    assert [item["reason"] for item in events if item["event"] == "account.code_not_sent"] == [
        "auth_unavailable"
    ]


async def test_web_page_limits_per_email_and_per_address(api, owner, supabase):
    tries = [(await _web_confirm(api, _email(owner), "000000")).status_code for _ in range(6)]
    assert tries == [422] * 5 + [429]
    others = [(await _web_confirm(api, f"{n}@example.test", "0")).status_code for n in range(5)]
    assert others == [422] * 4 + [429]  # ten tries from this address in total


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ({}, "valid email"),
        ({"email": "no-address"}, "valid email"),
        ({"email": "a@b", "code": CODE}, "tick the box"),
        ({"email": "a@b", "code": "12", "understood": "yes"}, "code is wrong"),
        ({f"f{n}": "x" for n in range(11)}, "valid email"),
    ],
)
async def test_incomplete_web_form(api, supabase, data, message):
    page = await api.post("/account/delete/confirm", data=data)
    assert page.status_code == 422
    assert re.search(rf'role="alert">[^<]*{message}', page.text)
    assert not supabase.verify.called


async def test_web_page_escapes_input(api, supabase):
    page = await _web_code(api, '"><script>x</script>@example.test')
    assert "<script" not in page.text
    assert "&lt;script&gt;" in page.text


async def test_web_page_says_when_it_does_not_work(api, owner, supabase, redis):
    redis.error = httpx.ConnectError("down")
    for page in (await _web_code(api, _email(owner)), await _web_confirm(api, _email(owner))):
        assert page.status_code == 503
        assert "does not work right now" in page.text
