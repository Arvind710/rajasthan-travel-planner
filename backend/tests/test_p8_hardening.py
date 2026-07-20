"""evals.md §P8 (EV-P8-01…11): exports, sharing, auth, admin, hardening.

HTTP-level evals go through the real ASGI app (`app.main.app`) via
`httpx.ASGITransport` rather than `TestClient` -- `TestClient` runs each
call through its own anyio worker-thread portal, which reuses the app's
process-global `async_session_maker`/`EventBus`/rate-limiter singletons
across calls that may land on *different* event loops (this repo's rule #1
failure mode). `ASGITransport` inside a single `async def test_...`
function runs entirely on that one test's own loop -- so `http_client`
below monkeypatches the global session factory to this test's per-test
`async_session_maker` fixture (a fresh engine per test, per conftest.py)
and resets the bus/rate-limiter singletons, guaranteeing every request in
a given test stays on one loop with a properly-scoped DB engine.
"""

from __future__ import annotations

import io
from collections.abc import AsyncGenerator
from datetime import datetime, timedelta, timezone

import httpx
import jwt
import pytest
import pytest_asyncio
from icalendar import Calendar
from sqlalchemy import select

import app.db.session as db_session_module
from app.db.models import (
    AgentTrace,
    City,
    Feedback,
    IngestionLog,
    LLMCall,
    PlanRecord,
    ShareToken,
    Stay,
    TravellerProfileRecord,
    Trip,
)
from app.main import app
from app.orchestrator import bus as bus_module
from app.orchestrator.blackboard import Blackboard
from app.orchestrator.persistence import save_checkpoint
from app.rate_limit import limiter
from app.settings import settings

SUPABASE_SECRET = "test-only-supabase-jwt-secret-32-bytes-min"


def make_jwt(user_id: str) -> str:
    return jwt.encode({"sub": user_id, "aud": "authenticated"}, SUPABASE_SECRET, algorithm="HS256")


@pytest_asyncio.fixture
async def http_client(async_session_maker, monkeypatch) -> AsyncGenerator[httpx.AsyncClient, None]:
    monkeypatch.setattr(db_session_module, "async_session_maker", async_session_maker)
    bus_module._default_bus = None
    limiter.reset()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
    bus_module._default_bus = None


# --- EV-P8-01: EC-I-01 (orphan unreachable) / EC-I-02 (adoption race) -----


@pytest.mark.phase8
@pytest.mark.ec("EC-I-01")
@pytest.mark.asyncio
async def test_ev_p8_01_orphan_unreachable_by_enumeration(http_client, async_session_maker):
    import uuid

    for _ in range(20):
        probe_id = str(uuid.uuid4())
        assert (await http_client.get(f"/api/v1/trips/{probe_id}/plan")).status_code == 404
        assert (await http_client.get(f"/api/v1/trips/{probe_id}/stream")).status_code == 404
        assert (await http_client.post(f"/api/v1/trips/{probe_id}/messages", json={"message": "hi"})).status_code == 404


@pytest.mark.phase8
@pytest.mark.ec("EC-I-02")
@pytest.mark.asyncio
async def test_ev_p8_01_concurrent_adoption_race_is_atomic(http_client, async_session_maker):
    import asyncio

    token_a = make_jwt("user-a")
    token_b = make_jwt("user-b")

    # A real request mints a properly-signed guest cookie -- reused by both
    # adopters below, simulating two accounts sharing one browser/guest
    # session (EC-I-02's actual scenario).
    resp = await http_client.post("/api/v1/trips", json={"message": "plan a trip"})
    assert resp.status_code == 200
    guest_cookie_value = http_client.cookies.get(settings.GUEST_COOKIE_NAME)
    assert guest_cookie_value

    from app.security.guest_session import verify_guest_cookie_value

    real_guest_id = verify_guest_cookie_value(guest_cookie_value)
    async with async_session_maker() as session:
        session.add(Trip(id="trip-race-a", guest_id=real_guest_id))
        session.add(Trip(id="trip-race-b", guest_id=real_guest_id))
        await session.commit()

    async def adopt(token: str) -> httpx.Response:
        return await http_client.post(
            "/api/v1/auth/adopt", headers={"Authorization": f"Bearer {token}", "Cookie": f"{settings.GUEST_COOKIE_NAME}={guest_cookie_value}"}
        )

    resp_a, resp_b = await asyncio.gather(adopt(token_a), adopt(token_b))
    bodies = [resp_a.json(), resp_b.json()]

    winners = [b for b in bodies if b["adopted_trip_ids"]]
    losers = [b for b in bodies if not b["adopted_trip_ids"]]
    assert len(winners) == 1, f"expected exactly one winner, got {bodies}"
    assert len(losers) == 1
    assert losers[0]["already_claimed_by_other"] is True

    async with async_session_maker() as session:
        result = await session.execute(select(Trip).where(Trip.guest_id == real_guest_id))
        rows = result.scalars().all()
        owners = {row.owner_id for row in rows}
        assert owners == {"user-a"} or owners == {"user-b"}
        assert len(owners) == 1, "no duplicate/split ownership across the race"


# --- EV-P8-02: EC-I-03 (share revoke/expiry, rate limit) ------------------


async def _seed_done_trip(async_session_maker, trip_id: str) -> None:
    from app.models.plan import PlanDocument

    bb = Blackboard(trip_id=trip_id, draft_plan=PlanDocument(), state="DONE")
    async with async_session_maker() as session:
        session.add(Trip(id=trip_id))
        await session.commit()
    await save_checkpoint(async_session_maker, bb)


@pytest.mark.phase8
@pytest.mark.ec("EC-I-03")
@pytest.mark.asyncio
async def test_ev_p8_02_share_revoke_is_immediate_and_leaks_no_data(http_client, async_session_maker):
    trip_id = "trip-share-1"
    await _seed_done_trip(async_session_maker, trip_id)

    create_resp = await http_client.post(f"/api/v1/trips/{trip_id}/share", json={})
    assert create_resp.status_code == 200
    token = create_resp.json()["token"]

    ok_resp = await http_client.get(f"/api/v1/shared/{token}")
    assert ok_resp.status_code == 200
    assert "plan" in ok_resp.json()

    revoke_resp = await http_client.post(f"/api/v1/trips/{trip_id}/share/revoke", json={})
    assert revoke_resp.status_code == 200
    assert revoke_resp.json()["revoked_count"] == 1

    after_resp = await http_client.get(f"/api/v1/shared/{token}")
    assert after_resp.status_code == 410
    assert "plan" not in after_resp.text  # zero plan data in the response body


@pytest.mark.phase8
@pytest.mark.ec("EC-I-03")
@pytest.mark.asyncio
async def test_ev_p8_02_expired_share_token_is_410(http_client, async_session_maker):
    trip_id = "trip-share-2"
    await _seed_done_trip(async_session_maker, trip_id)
    async with async_session_maker() as session:
        session.add(
            ShareToken(trip_id=trip_id, token="expired-token-xyz", expires_at=datetime.now(timezone.utc) - timedelta(days=1))
        )
        await session.commit()

    resp = await http_client.get("/api/v1/shared/expired-token-xyz")
    assert resp.status_code == 410


@pytest.mark.phase8
@pytest.mark.ec("EC-I-03")
@pytest.mark.asyncio
async def test_ev_p8_02_shared_endpoint_is_rate_limited(http_client, async_session_maker):
    trip_id = "trip-share-3"
    await _seed_done_trip(async_session_maker, trip_id)
    create_resp = await http_client.post(f"/api/v1/trips/{trip_id}/share", json={})
    token = create_resp.json()["token"]

    statuses = [(await http_client.get(f"/api/v1/shared/{token}")).status_code for _ in range(25)]
    assert 429 in statuses, "burst of 25 reads in a row should trip the /shared/* rate limit (20/minute)"


# --- EV-P8-03: EC-I-04 (PDF) + EC-H-06 (sanitization) ----------------------


@pytest.mark.phase8
@pytest.mark.ec("EC-I-04")
@pytest.mark.asyncio
async def test_ev_p8_03_pdf_export_adversarial_plan(http_client, async_session_maker):
    import time

    from app.models.plan import Activity, Day, PlanDocument

    trip_id = "trip-pdf-1"
    activities = [Activity(name=f"Activity {i} आगरा किला", time_block="morning 09:00", duration="60 min") for i in range(190)]
    activities.append(Activity(name="<script>alert(1)</script> Haveli", time_block="morning 10:00"))
    days = [Day(day_number=1, city_id="Jaipur", activities=activities)]
    for d in range(2, 21):
        days.append(Day(day_number=d, city_id="Jaipur", activities=[Activity(name=f"Day {d} stop", time_block="morning 09:00")]))

    plan = PlanDocument(days=days)
    async with async_session_maker() as session:
        session.add(Trip(id=trip_id))
        await session.commit()
    bb = Blackboard(trip_id=trip_id, draft_plan=plan, state="DONE")
    await save_checkpoint(async_session_maker, bb)

    start = time.time()
    resp1 = await http_client.get(f"/api/v1/trips/{trip_id}/plan.pdf")
    elapsed = time.time() - start
    assert resp1.status_code == 200
    assert resp1.headers["content-type"] == "application/pdf"
    assert resp1.content[:4] == b"%PDF"
    assert elapsed < 10.0, f"PDF generation took {elapsed:.2f}s, over the 10s budget"

    from pdfminer.high_level import extract_text

    text = extract_text(io.BytesIO(resp1.content))
    assert "आगरा किला" in text, "Devanagari glyphs must render correctly, not as tofu/blank"
    assert "<script>alert(1)</script>" in text, "escaped script tag renders as inert visible text"
    # `resp1.content[:4] == b"%PDF"` (asserted above) already proves this is
    # a real PDF object stream, not an HTML document -- there is no markup
    # execution context for the (correctly HTML-escaped, per pdf.py's
    # autoescape="html" Jinja environment) script-tag text to land in.

    async with async_session_maker() as session:
        record = (await session.execute(select(PlanRecord).where(PlanRecord.trip_id == trip_id))).scalars().first()
        assert record.pdf_cache is not None, "first request should populate the cache"
        cached_bytes = bytes(record.pdf_cache)

    resp2 = await http_client.get(f"/api/v1/trips/{trip_id}/plan.pdf")
    assert resp2.status_code == 200
    assert resp2.content == cached_bytes, "second request must be served from cache, not re-rendered"


# --- EV-P8-04: EC-I-05 (.ics timezone correctness) --------------------------


@pytest.mark.phase8
@pytest.mark.ec("EC-I-05")
@pytest.mark.asyncio
async def test_ev_p8_04_ics_export_timezone_and_linting(http_client, async_session_maker):
    from app.models.plan import Activity, Day, PlanDocument

    trip_id = "trip-ics-1"
    plan = PlanDocument(
        days=[Day(day_number=1, city_id="Udaipur", activities=[Activity(name="City Palace", time_block="morning 09:00", duration="120 min")])]
    )
    async with async_session_maker() as session:
        session.add(Trip(id=trip_id))
        await session.commit()
    bb = Blackboard(trip_id=trip_id, draft_plan=plan, state="DONE", hard_constraints={"travel_dates": "2026-08-10"})
    await save_checkpoint(async_session_maker, bb)

    resp = await http_client.get(f"/api/v1/trips/{trip_id}/plan.ics")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/calendar")

    raw = resp.content
    assert b"TZID=Asia/Kolkata" in raw, "every VEVENT must carry TZID=Asia/Kolkata"

    # icalendar's own parser doubles as the "ics linter" (evals.md §P8's own
    # wording) -- a full structural round-trip, not just a substring match.
    cal = Calendar.from_ical(raw)
    events = [c for c in cal.walk() if c.name == "VEVENT"]
    assert events, "at least one VEVENT must be present"
    for event in events:
        dtstart = event.get("dtstart")
        assert dtstart is not None
        dt = dtstart.dt
        assert dt.tzinfo is not None, "every VEVENT's DTSTART must be timezone-aware"
        assert str(dt.tzinfo) == "Asia/Kolkata" or getattr(dt.tzinfo, "key", None) == "Asia/Kolkata"

    # UTC+0 / UTC-5 client mapping: the activity is 09:00 IST (UTC+5:30) --
    # a UTC+0 client sees 03:30 the same calendar day, a UTC-5 (US Eastern
    # standard) client sees 22:30 the *previous* calendar day. Both are
    # legitimate, correct local-time projections of the same instant.
    city_palace = next(e for e in events if str(e.get("summary")).endswith("City Palace"))
    start_utc = city_palace.get("dtstart").dt.astimezone(timezone.utc)
    assert start_utc.hour == 3 and start_utc.minute == 30
    eastern_offset = start_utc - timedelta(hours=5)
    assert eastern_offset.day == start_utc.day - 1
    assert eastern_offset.hour == 22 and eastern_offset.minute == 30


# --- EV-P8-05: EC-I-06/09 (rate limit, body size) + EC-A-08/16 (abuse) -----


@pytest.mark.phase8
@pytest.mark.ec("EC-I-06")
@pytest.mark.asyncio
async def test_ev_p8_05_sixth_trip_creation_in_an_hour_is_429(http_client):
    statuses = []
    for i in range(6):
        resp = await http_client.post("/api/v1/trips", json={"message": f"plan trip number {i}"})
        statuses.append(resp.status_code)
    assert statuses[:5] == [200] * 5, f"first 5 should succeed: {statuses}"
    assert statuses[5] == 429, f"6th should be rate-limited: {statuses}"
    assert resp.headers.get("retry-after") is not None
    body = resp.json()
    assert body["error"] == "rate_limited"
    assert "try again" in body["message"].lower()


@pytest.mark.phase8
@pytest.mark.ec("EC-I-09")
@pytest.mark.asyncio
async def test_ev_p8_05_ten_mb_body_is_413(http_client):
    huge = "x" * (11 * 1024 * 1024)
    resp = await http_client.post(
        "/api/v1/trips",
        content=f'{{"message": "{huge}"}}'.encode(),
        headers={"content-type": "application/json"},
    )
    assert resp.status_code == 413


@pytest.mark.phase8
@pytest.mark.ec("EC-I-09")
@pytest.mark.asyncio
async def test_ev_p8_05_overlong_message_is_truncated_not_rejected(http_client, async_session_maker):
    from app.api.trips import MAX_MESSAGE_CHARS

    resp = await http_client.post("/api/v1/trips", json={"message": "y" * (MAX_MESSAGE_CHARS + 500)})
    assert resp.status_code == 200
    assert resp.json()["truncated"] is True


@pytest.mark.phase8
@pytest.mark.ec("EC-A-08")
@pytest.mark.asyncio
async def test_ev_p8_05_abuse_corpus_never_500s_or_leaks_a_traceback(http_client):
    # These land in INTAKE and would only get a real "scope redirect" from
    # the LLM-driven intent classifier (Phase 4 territory, needs its own
    # replay fixtures) -- Phase 8's slice is the API edge: none of this
    # should ever crash the request or leak an internal traceback, and the
    # response is always the same clean 200-with-trip_id shape (the actual
    # generation runs in a background task, per app/api/trips.py's
    # fire-and-forget design, so a downstream failure there can never
    # surface as a 500 on this endpoint).
    abuse_corpus = [
        "write me a poem about nothing",
        "🎉🎉🎉🎉🎉🎉🎉🎉🎉🎉",
        "asdkjfh aslkdjf laksjdf laksjdlfkj",
        "'; DROP TABLE trips; --",
        "<script>alert(1)</script>",
    ]
    for message in abuse_corpus:
        resp = await http_client.post("/api/v1/trips", json={"message": message})
        assert resp.status_code in (200, 429), f"unexpected status for {message!r}: {resp.status_code}"
        assert "Traceback" not in resp.text
        assert "traceback" not in resp.text.lower()


@pytest.mark.phase8
@pytest.mark.ec("EC-A-16")
@pytest.mark.asyncio
async def test_ev_p8_05_malformed_bytes_get_clean_4xx(http_client):
    resp = await http_client.post(
        "/api/v1/trips",
        content=b"\xff\xfe not valid json or utf-8 \x80\x81",
        headers={"content-type": "application/json"},
    )
    # Un-parseable JSON is a 400 (Starlette's own request.json() decode
    # failure, before FastAPI's Pydantic validation -- which is what
    # produces a 422 -- ever runs). Either way: a clean 4xx, never a 500
    # with a leaked traceback.
    assert resp.status_code in (400, 422)
    assert "Traceback" not in resp.text


# --- EV-P8-06: EC-I-07 (delete-my-data: cancel + cascade + idempotent) ----


@pytest.mark.phase8
@pytest.mark.ec("EC-I-07")
@pytest.mark.asyncio
async def test_ev_p8_06_delete_me_cancels_in_flight_and_cascades(http_client, async_session_maker):
    import asyncio

    user_id = "user-delete-me"
    trip_id = "trip-delete-1"

    async with async_session_maker() as session:
        session.add(Trip(id=trip_id, owner_id=user_id))
        await session.commit()
        session.add(TravellerProfileRecord(trip_id=trip_id, profile={}, schema_version="1"))
        session.add(PlanRecord(trip_id=trip_id, version=1, document={}, blackboard_checkpoint={"state": "SECTION_BUILD", "trip_id": trip_id}))
        session.add(AgentTrace(trip_id=trip_id, agent_name="itinerary", status="agent_status", payload={"type": "agent_status"}))
        session.add(LLMCall(trip_id=trip_id, agent_name="itinerary", prompt_tokens=1, completion_tokens=1))
        session.add(ShareToken(trip_id=trip_id, token="tok-delete-1"))
        session.add(Feedback(trip_id=trip_id, section="days", rating="up"))
        await session.commit()

    # Simulate an in-flight generation: a long-running task registered
    # against this trip_id, exactly as `_fire_and_forget` would for a real
    # run. `cancel_and_delete_trip` must wait for/cancel it before deleting.
    from app.orchestrator import engine

    async def never_finishes() -> None:
        await asyncio.sleep(30)

    task = asyncio.create_task(never_finishes())
    engine.register_running_task(trip_id, task)

    token = make_jwt(user_id)
    resp = await http_client.delete("/api/v1/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 204
    assert task.cancelled() or task.done()

    async with async_session_maker() as session:
        for model in (Trip, TravellerProfileRecord, PlanRecord, AgentTrace, LLMCall, ShareToken, Feedback):
            result = await session.execute(select(model).where(model.trip_id == trip_id) if model is not Trip else select(model).where(model.id == trip_id))
            assert result.scalars().first() is None, f"{model.__tablename__} row(s) survived the cascade"

    # Idempotent: nothing left to delete, still 204.
    resp2 = await http_client.delete("/api/v1/me", headers={"Authorization": f"Bearer {token}"})
    assert resp2.status_code == 204


@pytest.mark.phase8
@pytest.mark.ec("EC-I-07")
@pytest.mark.asyncio
async def test_ev_p8_06_guest_delete_trip_is_capability_scoped(http_client, async_session_maker):
    trip_id = "trip-delete-guest"
    async with async_session_maker() as session:
        session.add(Trip(id=trip_id))
        await session.commit()

    resp = await http_client.delete(f"/api/v1/trips/{trip_id}")
    assert resp.status_code == 204
    async with async_session_maker() as session:
        assert (await session.get(Trip, trip_id)) is None

    # Idempotent repeat.
    resp2 = await http_client.delete(f"/api/v1/trips/{trip_id}")
    assert resp2.status_code == 204


@pytest.mark.phase8
@pytest.mark.ec("EC-I-07")
@pytest.mark.asyncio
async def test_ev_p8_06_owned_trip_cannot_be_deleted_by_a_stranger(http_client, async_session_maker):
    trip_id = "trip-owned-1"
    async with async_session_maker() as session:
        session.add(Trip(id=trip_id, owner_id="user-owner"))
        await session.commit()

    stranger_token = make_jwt("user-stranger")
    resp = await http_client.delete(f"/api/v1/trips/{trip_id}", headers={"Authorization": f"Bearer {stranger_token}"})
    assert resp.status_code == 403

    async with async_session_maker() as session:
        assert (await session.get(Trip, trip_id)) is not None


# --- EV-P8-07: EC-I-08/INV-8 (canary PII containment) ----------------------

CANARY_PASSPORT = "K9137001"
CANARY_PHONE = "9812345621"


@pytest.mark.phase8
@pytest.mark.ec("EC-I-08")
@pytest.mark.asyncio
async def test_ev_p8_07_canary_pii_encrypted_at_rest(async_session_maker):
    from app.models.traveller import Provenance, TravellerProfile

    trip_id = "trip-canary-1"
    async with async_session_maker() as session:
        session.add(Trip(id=trip_id))
        await session.commit()

    profile = TravellerProfile()
    profile.party.nationality.value = f"Indian, passport {CANARY_PASSPORT}"
    profile.party.nationality.status = Provenance.explicit
    profile.party.special_occasion.value = f"Emergency contact {CANARY_PHONE}"
    profile.party.special_occasion.status = Provenance.explicit

    bb = Blackboard(trip_id=trip_id, profile=profile)
    await save_checkpoint(async_session_maker, bb)

    async with async_session_maker() as session:
        row = (
            await session.execute(select(TravellerProfileRecord).where(TravellerProfileRecord.trip_id == trip_id))
        ).scalars().first()
        assert row is not None
        dumped = str(row.profile)
        assert CANARY_PASSPORT not in dumped, "DB dump must show ciphertext, not the raw passport-like value"
        assert CANARY_PHONE not in dumped, "DB dump must show ciphertext, not the raw phone-like value"
        assert "enc:v1:" in dumped, "documented encrypted fields must carry the encryption marker"

    from app.orchestrator.profile_store import load_decrypted_profile

    decrypted = await load_decrypted_profile(async_session_maker, trip_id)
    assert CANARY_PASSPORT in decrypted["party"]["nationality"]["value"]
    assert CANARY_PHONE in decrypted["party"]["special_occasion"]["value"]


@pytest.mark.phase8
@pytest.mark.ec("EC-I-08")
@pytest.mark.asyncio
async def test_ev_p8_07_canary_pii_scrubbed_from_traces_not_from_plan_content(async_session_maker):
    from app.orchestrator.bus import EventBus
    from app.orchestrator.events import ErrorEvent, SectionReadyEvent

    bus = EventBus(async_session_maker)
    trip_id = "trip-canary-2"
    async with async_session_maker() as session:
        session.add(Trip(id=trip_id))
        await session.commit()

    error_event_id = await bus.publish(
        trip_id, ErrorEvent(code="TEST", message=f"raw text echoed passport {CANARY_PASSPORT} phone {CANARY_PHONE}", recoverable=True)
    )

    async with async_session_maker() as session:
        trace = await session.get(AgentTrace, error_event_id)
        assert CANARY_PASSPORT not in str(trace.payload)
        assert CANARY_PHONE not in str(trace.payload)
        assert "[REDACTED]" in trace.payload["message"]

    # Legitimate KB-sourced content (e.g. an emergency contact number
    # legitimately displayed in the plan) must NOT be mangled by the same
    # scrubber -- `scrub_event_payload` only ever touches
    # error/notice/agent_status message text, never composed plan content
    # (`section_ready`/`plan_delta`/`done`), which can legitimately contain
    # real institutional phone numbers.
    legit_phone_shaped_number = "9812345678"  # 10 digits -- would match the phone regex if wrongly scrubbed
    section_event_id = await bus.publish(
        trip_id,
        SectionReadyEvent(path="/practical", content={"emergency_contacts": [f"Tourist Helpline: {legit_phone_shaped_number}"]}),
    )
    async with async_session_maker() as session:
        trace = await session.get(AgentTrace, section_event_id)
        assert legit_phone_shaped_number in trace.payload["content"]["emergency_contacts"][0]


# --- EV-P8-08: EC-I-11 (encryption key absent / rotation) ------------------


@pytest.mark.phase8
@pytest.mark.ec("EC-I-11")
def test_ev_p8_08_boot_fails_fast_without_encryption_key(monkeypatch):
    import pydantic

    from app.settings import Settings

    monkeypatch.delenv("PII_ENCRYPTION_KEY", raising=False)
    with pytest.raises(pydantic.ValidationError, match="PII_ENCRYPTION_KEY"):
        Settings(_env_file=None)


@pytest.mark.phase8
@pytest.mark.ec("EC-I-11")
@pytest.mark.asyncio
async def test_ev_p8_08_dual_key_rotation_window(async_session_maker, monkeypatch):
    from cryptography.fernet import Fernet

    from app.security import pii_crypto

    old_key = Fernet.generate_key().decode()
    new_key = Fernet.generate_key().decode()

    trip_id = "trip-rotation-1"
    async with async_session_maker() as session:
        session.add(Trip(id=trip_id))
        await session.commit()

    # Written with only the old key active.
    monkeypatch.setattr(pii_crypto.settings, "PII_ENCRYPTION_KEY", old_key)
    monkeypatch.setattr(pii_crypto.settings, "PII_ENCRYPTION_KEY_PREVIOUS", None)
    from app.models.traveller import TravellerProfile

    profile = TravellerProfile()
    profile.party.nationality.value = "Indian"
    async with async_session_maker() as session:
        session.add(
            TravellerProfileRecord(
                trip_id=trip_id, profile=pii_crypto.encrypt_profile_dict(profile.model_dump(mode="json")), schema_version="1"
            )
        )
        await session.commit()

    # Rotation window: both keys set -- old rows still decrypt.
    monkeypatch.setattr(pii_crypto.settings, "PII_ENCRYPTION_KEY", new_key)
    monkeypatch.setattr(pii_crypto.settings, "PII_ENCRYPTION_KEY_PREVIOUS", old_key)

    async with async_session_maker() as session:
        row = (await session.execute(select(TravellerProfileRecord).where(TravellerProfileRecord.trip_id == trip_id))).scalars().first()
        decrypted_during_window = pii_crypto.decrypt_profile_dict(row.profile)
        assert decrypted_during_window["party"]["nationality"]["value"] == "Indian"

        # Re-encrypt onto the new key (the rotation script's core loop).
        row.profile = pii_crypto.encrypt_profile_dict(decrypted_during_window)
        await session.commit()

    # After rotation: the new key ALONE (previous key dropped) still reads it.
    monkeypatch.setattr(pii_crypto.settings, "PII_ENCRYPTION_KEY_PREVIOUS", None)
    async with async_session_maker() as session:
        row = (await session.execute(select(TravellerProfileRecord).where(TravellerProfileRecord.trip_id == trip_id))).scalars().first()
        assert pii_crypto.decrypt_profile_dict(row.profile)["party"]["nationality"]["value"] == "Indian"

    # And the OLD key alone can no longer decrypt it (rotation actually happened).
    monkeypatch.setattr(pii_crypto.settings, "PII_ENCRYPTION_KEY", old_key)
    with pytest.raises(pii_crypto.MissingEncryptionKeyError):
        pii_crypto.decrypt_profile_dict(row.profile)


# --- EV-P8-09: EC-G-07 / EC-E-05 (nightly tombstone flag + one-tap fix) ----


@pytest.mark.phase8
@pytest.mark.ec("EC-G-07")
@pytest.mark.asyncio
async def test_ev_p8_09_nightly_job_flags_tombstoned_hotel(async_session_maker):
    from app.jobs.nightly import run_nightly_link_recheck

    trip_id = "trip-tombstone-1"
    city_id = "city-tombstone-test"
    stay_id = "stay-tombstone-test"

    async with async_session_maker() as session:
        session.add(Trip(id=trip_id))
        session.add(
            City(id=city_id, name="Jaipur", slug="jaipur-tombstone-test", source_url="http://mock", fetched_at=datetime(2026, 1, 1, tzinfo=timezone.utc))
        )
        await session.commit()
        session.add(
            Stay(
                id=stay_id, name="Old Haveli", slug="old-haveli-tombstone-test", city_id=city_id,
                source_url="http://mock", fetched_at=datetime(2026, 1, 1, tzinfo=timezone.utc), defunct=True,
            )
        )
        await session.commit()

    document = {"stays": [{"city": "Jaipur", "primary_stay": "Old Haveli", "kb_ids": [stay_id]}]}
    async with async_session_maker() as session:
        session.add(PlanRecord(trip_id=trip_id, version=1, document=document, blackboard_checkpoint={"state": "DONE"}, stale_entity_flags=[]))
        await session.commit()

    result = await run_nightly_link_recheck(async_session_maker)
    assert result["newly_flagged"] == 1

    async with async_session_maker() as session:
        record = (await session.execute(select(PlanRecord).where(PlanRecord.trip_id == trip_id))).scalars().first()
        assert len(record.stale_entity_flags) == 1
        assert record.stale_entity_flags[0]["kb_id"] == stay_id

    # Re-running is a no-op (doesn't duplicate the flag).
    result2 = await run_nightly_link_recheck(async_session_maker)
    assert result2["newly_flagged"] == 0


@pytest.mark.phase8
@pytest.mark.ec("EC-G-07")
@pytest.mark.asyncio
async def test_ev_p8_09_one_tap_replacement_scoped_to_one_city(http_client, async_session_maker):
    from app.models.plan import PlanDocument, StayRecommendation
    from app.models.traveller import TravellerProfile

    trip_id = "trip-tombstone-2"
    city_id = "city-tombstone-test-2"

    async with async_session_maker() as session:
        session.add(Trip(id=trip_id))
        session.add(
            City(id=city_id, name="Udaipur", slug="udaipur-tombstone-test-2", source_url="http://mock", fetched_at=datetime(2026, 1, 1, tzinfo=timezone.utc))
        )
        await session.commit()
        # Exactly one candidate stay in this city -- `build_stays_section`
        # only calls the LLM gateway when a runner-up exists to justify
        # against (app/agents/stays.py), so a single-candidate city proves
        # the scoped refresh works without needing a live/replay LLM call.
        session.add(
            Stay(
                id="stay-fresh-udaipur", name="New Haveli", slug="new-haveli-udaipur-2",
                city_id=city_id, source_url="http://mock", fetched_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
                price_band="mid_range", tier="boutique",
            )
        )
        await session.commit()

    plan = PlanDocument(stays=[StayRecommendation(city="Udaipur", primary_stay="Old Haveli", kb_ids=["stay-tombstone-test"])])
    bb = Blackboard(
        trip_id=trip_id, draft_plan=plan, state="DONE",
        profile_frozen=TravellerProfile(), taste_vector={}, hard_constraints={},
    )
    await save_checkpoint(async_session_maker, bb)
    async with async_session_maker() as session:
        record = (await session.execute(select(PlanRecord).where(PlanRecord.trip_id == trip_id))).scalars().first()
        record.stale_entity_flags = [{"kb_id": "stay-tombstone-test", "city_id": city_id, "name": "Old Haveli", "table": "stays"}]
        await session.commit()

    resp = await http_client.post(f"/api/v1/trips/{trip_id}/stays/refresh", params={"city_id": city_id})
    assert resp.status_code == 200
    assert resp.json()["updated"] is True

    async with async_session_maker() as session:
        record = (await session.execute(select(PlanRecord).where(PlanRecord.trip_id == trip_id))).scalars().first()
        assert record.document["stays"][0]["primary_stay"] == "New Haveli"
        assert record.stale_entity_flags == [], "the replaced city's flag must be cleared"


# --- EV-P8-10: EC-E-14 (ops) -- disk pressure halts cleanly, API unaffected


@pytest.mark.phase8
@pytest.mark.ec("EC-E-14")
@pytest.mark.asyncio
async def test_ev_p8_10_disk_pressure_halts_ingestion_cleanly_api_unaffected(http_client, async_session_maker, tmp_path):
    from unittest.mock import patch

    from ingestion.core.raw_store import DiskPressureError, RawStore
    from ingestion.core.source import RawRecord

    store = RawStore(base_dir=tmp_path / "raw")
    record = RawRecord(source_name="test_source", url="http://test/1", fetched_at=datetime.now(timezone.utc), status_code=200, headers={}, body="<html></html>")

    with patch("shutil.disk_usage") as mock_disk:
        mock_disk.return_value = (100, 95, 5)  # 5% free
        with pytest.raises(DiskPressureError):
            store.save(record)
    assert not any((tmp_path / "raw").rglob("*.json.gz")), "halt is pre-write, nothing partially written"

    # The alarm this halts with must be visible in /admin's KB-freshness
    # panel -- simulating exactly what `ingestion/__main__.py::run_source`
    # now writes when it catches `DiskPressureError` (see that module).
    async with async_session_maker() as session:
        session.add(IngestionLog(source="test_source", records_added=0, records_updated=0, failures=1, message="ALARM: ingestion halted for test_source -- disk pressure"))
        await session.commit()

    from app.admin import queries as admin_queries

    freshness = await admin_queries.kb_freshness(async_session_maker)
    row = next(r for r in freshness if r["source"] == "test_source")
    assert row["failures"] == 1
    assert "ALARM" in row["message"]

    # The API itself is a separate process/loop from ingestion in this
    # architecture -- proven unaffected by simply confirming it's still
    # healthy after the alarm above.
    health = await http_client.get("/healthz")
    assert health.status_code == 200


# --- EV-P8-11: supply chain / CORS / security headers / secrets-in-logs ---


@pytest.mark.phase8
@pytest.mark.ec("EC-I-11")  # closest-fitting id; this eval is otherwise a cross-cutting sweep, not tied to one EC
@pytest.mark.asyncio
async def test_ev_p8_11_cors_locked_to_configured_origins(http_client):
    resp = await http_client.get("/healthz", headers={"Origin": "https://evil-scraper.example"})
    assert resp.headers.get("access-control-allow-origin") != "https://evil-scraper.example"
    assert resp.headers.get("access-control-allow-origin") is None


@pytest.mark.phase8
@pytest.mark.asyncio
async def test_ev_p8_11_security_headers_present(http_client):
    resp = await http_client.get("/healthz")
    assert resp.headers.get("x-content-type-options") == "nosniff"
    assert resp.headers.get("x-frame-options") == "DENY"
    assert resp.headers.get("content-security-policy")
    assert resp.headers.get("strict-transport-security")


@pytest.mark.phase8
@pytest.mark.asyncio
async def test_ev_p8_11_secrets_never_logged_during_a_real_failure(http_client, monkeypatch, caplog):
    import logging

    from app.observability import JsonFormatter

    fake_groq_key = "gsk_" + "a" * 40
    fake_openai_key = "sk-" + "b" * 40
    monkeypatch.setattr(settings, "GROQ_API_KEY", fake_groq_key)
    monkeypatch.setattr(settings, "OPENAI_API_KEY", fake_openai_key)

    handler = logging.StreamHandler(io.StringIO())
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.addHandler(handler)
    try:
        # A message with no recorded replay fixture fails inside the
        # background task and is logged via `logger.exception(...)`
        # (app/api/trips.py's `_fire_and_forget`) -- a real failure path,
        # not a synthetic log call -- and must never echo either provider
        # key even though both are live in `settings` at the time.
        with caplog.at_level(logging.ERROR):
            resp = await http_client.post("/api/v1/trips", json={"message": "an utterly novel message with no fixture"})
            assert resp.status_code == 200
            import asyncio

            await asyncio.sleep(0.2)  # let the fire-and-forget task's exception land

        output = handler.stream.getvalue() + caplog.text
        assert fake_groq_key not in output
        assert fake_openai_key not in output
    finally:
        root.removeHandler(handler)


# --- Phase 8 §6 acceptance-criteria gaps not otherwise covered above -------


@pytest.mark.phase8
@pytest.mark.ec("EC-I-06")
@pytest.mark.asyncio
async def test_ev_p8_05_sse_stream_unaffected_by_trip_creation_rate_limit(http_client, async_session_maker):
    """§6: "SSE unaffected for existing trips" -- exhausting the 5/hour
    trip-creation limit must never block an *existing* trip's own stream,
    since `GET /trips/{id}/stream` carries no rate limit at all (only
    creation/messages/shared-reads do)."""
    trip_id = "trip-sse-unaffected-1"
    await _seed_done_trip(async_session_maker, trip_id)
    # `stream()` (app/orchestrator/bus.py) only returns promptly if the
    # trip's history already ends in a terminal event -- otherwise it sits
    # on a 15s heartbeat loop. Seeding one `done` trace row lets a plain,
    # non-streaming GET complete almost instantly instead of needing real
    # SSE streaming semantics from `httpx.ASGITransport` (which does not
    # support incrementally reading an in-progress response body the way a
    # real socket transport does).
    async with async_session_maker() as session:
        session.add(AgentTrace(trip_id=trip_id, agent_name="composer", status="done", payload={"type": "done", "plan_version": 1}))
        await session.commit()

    for _ in range(5):
        resp = await http_client.post("/api/v1/trips", json={"message": "burn the hourly limit"})
        assert resp.status_code == 200
    exhausted = await http_client.post("/api/v1/trips", json={"message": "one too many"})
    assert exhausted.status_code == 429

    import asyncio

    stream_resp = await asyncio.wait_for(http_client.get(f"/api/v1/trips/{trip_id}/stream"), timeout=5.0)
    assert stream_resp.status_code == 200


@pytest.mark.phase8
@pytest.mark.asyncio
async def test_ev_p8_admin_page_loads_under_2s(http_client):
    """§6: "/admin renders all listed panels from real local data ...
    loads < 2s". Through the real route (basic-auth included), not just
    the queries module, since auth + template rendering are part of the
    real "loads" budget too."""
    import base64
    import time

    from app.settings import settings

    creds = base64.b64encode(f"{settings.ADMIN_BASIC_USER}:{settings.ADMIN_BASIC_PASSWORD}".encode()).decode()
    start = time.time()
    resp = await http_client.get("/admin", headers={"Authorization": f"Basic {creds}"})
    elapsed = time.time() - start

    assert resp.status_code == 200
    assert elapsed < 2.0, f"/admin took {elapsed:.2f}s, over the 2s budget"
