"""Phase 5 §4.8 Verification Agent test harness -- evals.md §0.3's standard
`mock_http` fixture. Built on `httpx.MockTransport` (shipped inside httpx
itself, already a project dependency) rather than a literal local server
process: it intercepts every outbound request at the transport layer and
returns a canned response with real httpx-level semantics (status codes,
redirect-following, raised timeouts) -- functionally identical to a local
server for what Suite E needs, with zero socket/port management and zero
risk of flakiness or an accidental real network hit in CI.
"""

from __future__ import annotations

import re
from collections.abc import Callable

import httpx


class MockHttpRouter:
    """Register URL-substring/regex routes, then hand `client_factory()` to
    `EngineContext(http_client_factory=...)` (or call it directly in a
    Verification Agent unit test). Unmatched URLs get a healthy 200 OK --
    most links in a scenario are fine; a test only needs to route the ones
    it's specifically exercising."""

    def __init__(self) -> None:
        self._routes: list[tuple[re.Pattern[str], dict]] = []
        self.calls: list[str] = []

    def route(
        self,
        pattern: str,
        *,
        status: int = 200,
        location: str | None = None,
        timeout: bool = False,
        body: str = "ok",
    ) -> None:
        self._routes.append((re.compile(pattern), {"status": status, "location": location, "timeout": timeout, "body": body}))

    async def _handler(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.calls.append(url)
        for pattern, spec in self._routes:
            if pattern.search(url):
                if spec["timeout"]:
                    raise httpx.TimeoutException("mock_http: simulated timeout", request=request)
                headers = {"Location": spec["location"]} if spec["location"] else {}
                return httpx.Response(spec["status"], headers=headers, text=spec["body"])
        return httpx.Response(200, text="ok")

    def client_factory(self) -> Callable[[], httpx.AsyncClient]:
        transport = httpx.MockTransport(self._handler)
        return lambda: httpx.AsyncClient(transport=transport)


def always_ok_client_factory() -> Callable[[], httpx.AsyncClient]:
    """For pipeline/golden-trip/demo tests that don't care about
    verification nuance -- every link comes back a healthy 200 OK, zero
    real network, fully deterministic."""

    async def _handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="ok")

    transport = httpx.MockTransport(_handler)
    return lambda: httpx.AsyncClient(transport=transport)


def always_dead_client_factory() -> Callable[[], httpx.AsyncClient]:
    """Every link 404s -- for a "the whole pass degrades gracefully" test."""

    async def _handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, text="not found")

    transport = httpx.MockTransport(_handler)
    return lambda: httpx.AsyncClient(transport=transport)
