import asyncio
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from ingestion.core.client import PoliteClient


@pytest.mark.asyncio
async def test_ev_p2_13_politeness_spacing_and_backoff():
    # Test per-domain spacing and exponential backoff
    client = PoliteClient(user_agent="RajasthanPlannerBot/0.1")
    client.default_delay = 0.5  # Use smaller delay for test speed

    # Mock robots.txt to always allow
    with patch.object(client, 'can_fetch', new_callable=AsyncMock) as mock_can_fetch:
        mock_can_fetch.return_value = True

        # Test 1: Concurrency and Spacing
        with patch.object(client.client, 'request', new_callable=AsyncMock) as mock_req:
            mock_req.return_value = httpx.Response(200)

            start_time = asyncio.get_event_loop().time()
            # Send 3 concurrent requests to the same domain
            tasks = [
                client.get("http://example.com/page1"),
                client.get("http://example.com/page2"),
                client.get("http://example.com/page3")
            ]
            await asyncio.gather(*tasks)
            end_time = asyncio.get_event_loop().time()

            # 3 requests with 0.5s delay between them means at least 2 delays = 1.0s total elapsed time
            elapsed = end_time - start_time
            assert elapsed >= 1.0, f"Expected at least 1.0s elapsed for 3 requests, got {elapsed}"
            assert mock_req.call_count == 3

        # Test 2: Exponential Backoff on 429
        # Reset domain locks/times for clean test
        client.last_request_time = {}

        with patch.object(client.client, 'request', new_callable=AsyncMock) as mock_req_429:
            # First two return 429, third returns 200
            mock_req_429.side_effect = [
                httpx.Response(429),
                httpx.Response(429),
                httpx.Response(200)
            ]

            # Using patch on asyncio.sleep to check backoff sequence
            sleep_calls = []
            original_sleep = asyncio.sleep

            async def track_sleep(delay):
                sleep_calls.append(delay)
                await original_sleep(0.01) # fast sleep for test

            with patch('asyncio.sleep', new_callable=lambda: track_sleep):
                # Execute request
                resp = await client.get("http://backoff.com/data")

                assert resp.status_code == 200
                assert mock_req_429.call_count == 3

                # Check backoff sequence. PoliteClient uses 2.0s, then doubles.
                # So we expect sleep(2.0), then sleep(4.0)
                assert len(sleep_calls) >= 2
                assert 2.0 in sleep_calls
                assert 4.0 in sleep_calls

    await client.close()
