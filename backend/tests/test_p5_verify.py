"""evals.md Suite E -- Verification Agent (EC-G-01...06 + EV-P5-E07),
against `mock_http` (see tests/fixtures/mock_http.py -- httpx.MockTransport-
backed, no real socket ever opens).
"""

from datetime import datetime, timezone

import pytest

from app.agents import verify

FAST_CONFIG = verify.VerifyConfig(
    wall_clock_budget_s=1.0, concurrency=5, per_request_timeout_s=0.3, max_retries=1, domain_failure_circuit_breaker=2
)


@pytest.mark.phase5
@pytest.mark.asyncio
@pytest.mark.ec("EC-G-01")
async def test_p5_verify_soft_404_redirect_never_classified_verified(mock_http):
    mock_http.route(r"/hotel/vanished$", status=301, location="http://ota.test/")
    async with mock_http.client_factory()() as client:
        results = await verify.verify_links([("k", "http://ota.test/hotel/vanished")], client=client, config=FAST_CONFIG)
    assert results["k"].status == verify.REDIRECTED
    assert results["k"].status != verify.VERIFIED


@pytest.mark.phase5
@pytest.mark.asyncio
@pytest.mark.ec("EC-G-02")
async def test_p5_verify_403_429_classified_unknown_not_dead(mock_http):
    mock_http.route(r"/blocked$", status=403)
    mock_http.route(r"/limited$", status=429)
    async with mock_http.client_factory()() as client:
        results = await verify.verify_links(
            [("a", "http://ota.test/blocked"), ("b", "http://ota.test/limited")], client=client, config=FAST_CONFIG
        )
    assert results["a"].status == verify.UNKNOWN
    assert results["b"].status == verify.UNKNOWN
    assert results["a"].status != verify.DEAD
    assert results["b"].status != verify.DEAD


@pytest.mark.phase5
@pytest.mark.asyncio
@pytest.mark.ec("EC-G-03")
async def test_p5_verify_domain_circuit_breaker_trips_after_n_failures(mock_http):
    mock_http.route(r"/dead", status=404)
    links = [(f"k{i}", f"http://dead-domain.test/dead{i}") for i in range(6)]
    async with mock_http.client_factory()() as client:
        results = await verify.verify_links(links, client=client, config=FAST_CONFIG)
    tripped = [r for r in results.values() if r.note == "domain circuit breaker tripped"]
    # With a circuit-breaker threshold of 2, at least the tail of the 6
    # requests must be short-circuited without a real request being made.
    assert len(tripped) >= 1
    # Other domains proceed unaffected.
    mock_http.route(r"/fine", status=200)
    async with mock_http.client_factory()() as client2:
        other = await verify.verify_links([("other", "http://healthy-domain.test/fine")], client=client2, config=FAST_CONFIG)
    assert other["other"].status == verify.VERIFIED


@pytest.mark.phase5
@pytest.mark.asyncio
@pytest.mark.ec("EC-G-04")
async def test_p5_verify_wall_clock_budget_yields_partial_coverage_never_blocks():
    import time

    router_config = verify.VerifyConfig(wall_clock_budget_s=0.3, concurrency=5, per_request_timeout_s=5.0, max_retries=0, domain_failure_circuit_breaker=10)

    import httpx

    async def handler(request: httpx.Request) -> httpx.Response:
        import asyncio as _asyncio

        await _asyncio.sleep(2.0)
        return httpx.Response(200)

    transport = httpx.MockTransport(handler)
    links = [(f"k{i}", f"http://slow.test/{i}") for i in range(5)]
    t0 = time.monotonic()
    async with httpx.AsyncClient(transport=transport) as client:
        results = await verify.verify_links(links, client=client, config=router_config)
    elapsed = time.monotonic() - t0

    assert elapsed < 2.0  # never blocks on the slow endpoints past its own budget
    assert all(r.status == verify.UNVERIFIED for r in results.values())
    assert len(results) == len(links)  # every link still gets *some* classification


@pytest.mark.phase5
@pytest.mark.ec("EC-G-05")
def test_p5_verify_price_conflict_live_wins_with_timestamp():
    now = datetime.now(timezone.utc)
    conflict = verify.check_price_conflict(kb_band_inr=4000.0, live_price_inr=13000.0, checked_at=now)
    assert conflict is not None
    assert conflict.live_price_inr == 13000.0
    assert conflict.ratio >= 3.0
    assert "live" in conflict.note.lower()

    no_conflict = verify.check_price_conflict(kb_band_inr=4000.0, live_price_inr=4500.0, checked_at=now)
    assert no_conflict is None


@pytest.mark.phase5
@pytest.mark.asyncio
@pytest.mark.ec("EC-G-06")
async def test_p5_verify_dead_direct_link_promotes_live_ota_alternate(mock_http):
    mock_http.route(r"/direct$", status=404)
    mock_http.route(r"/ota$", status=200)
    stays = [{
        "primary_stay": "Some Haveli",
        "rationale": "A fine pick.",
        "links": [
            {"label": "Official / direct site", "url": "http://direct.test/direct"},
            {"label": "Search on Booking.com", "url": "http://ota.test/ota"},
        ],
    }]
    async with mock_http.client_factory()() as client:
        links = verify.collect_links_from_candidates(stays, [])
        results = await verify.verify_links(links, client=client, config=FAST_CONFIG)
    updated_stays, _legs, node_status = verify.apply_verification(stays, [], results)
    # The property is retained -- never discarded over one dead URL.
    assert updated_stays[0]["primary_stay"] == "Some Haveli"
    # The dead direct link is dropped; the live OTA one is promoted to front.
    remaining_urls = [link["url"] for link in updated_stays[0]["links"]]
    assert "http://direct.test/direct" not in remaining_urls
    assert remaining_urls[0] == "http://ota.test/ota"
    assert node_status["stays:0"]["status"] in (verify.VERIFIED, verify.REDIRECTED)


@pytest.mark.phase5
@pytest.mark.asyncio
async def test_p5_verify_only_link_dead_strips_and_flags_never_leaves_dangling(mock_http):
    mock_http.route(r"/onlylink$", status=404)
    stays = [{"primary_stay": "Lonely Haveli", "rationale": None, "links": [{"label": "Official", "url": "http://ota.test/onlylink"}]}]
    async with mock_http.client_factory()() as client:
        links = verify.collect_links_from_candidates(stays, [])
        results = await verify.verify_links(links, client=client, config=FAST_CONFIG)
    updated_stays, _legs, node_status = verify.apply_verification(stays, [], results)
    assert updated_stays[0]["links"] == []
    assert "verify directly" in updated_stays[0]["rationale"].lower()
    assert node_status["stays:0"]["status"] == verify.DEAD


@pytest.mark.phase5
@pytest.mark.asyncio
@pytest.mark.ec("EC-G-04")
async def test_p5_verify_coverage_completeness_zero_unclassified_links(mock_http):
    """EV-P5-E07: every link handed to verify_links comes back with SOME
    classification -- zero unclassified."""
    mock_http.route(r"/a$", status=200)
    mock_http.route(r"/b$", status=404)
    mock_http.route(r"/c$", status=403)
    links = [("a", "http://ota.test/a"), ("b", "http://ota.test/b"), ("c", "http://ota.test/c")]
    async with mock_http.client_factory()() as client:
        results = await verify.verify_links(links, client=client, config=FAST_CONFIG)
    assert set(results.keys()) == {"a", "b", "c"}
    assert all(r.status in (verify.VERIFIED, verify.REDIRECTED, verify.UNKNOWN, verify.DEAD, verify.UNVERIFIED) for r in results.values())
