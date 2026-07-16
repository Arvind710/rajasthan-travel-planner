from unittest.mock import AsyncMock, patch

import httpx
import pytest

from ingestion.core.client import PoliteClient


@pytest.mark.phase2
@pytest.mark.ec("EC-E-02")
@pytest.mark.asyncio
async def test_robots_txt_honoured():
    client = PoliteClient(user_agent="RajasthanPlannerBot/0.1")

    # Mock httpx response for robots.txt
    mock_resp = httpx.Response(
        200,
        text="User-agent: *\nDisallow: /private/\n"
    )

    with patch.object(client.client, 'get', new_callable=AsyncMock) as mock_get:
        mock_get.return_value = mock_resp

        # Should be allowed
        allowed = await client.can_fetch("http://example.com/public/")
        assert allowed is True

        # Should be denied
        denied = await client.can_fetch("http://example.com/private/data")
        assert denied is False

        # Ensure exception is raised on request
        with pytest.raises(Exception, match="robots.txt disallows fetching"):
            await client.get("http://example.com/private/data")
