import asyncio
import logging
import urllib.robotparser
from urllib.parse import urlparse

import httpx

logger = logging.getLogger(__name__)

class PoliteClient:
    def __init__(self, user_agent: str = "RajasthanPlannerBot/0.1 (+contact email)"):
        self.user_agent = user_agent
        self.client = httpx.AsyncClient(headers={"User-Agent": self.user_agent}, follow_redirects=True)
        self.robots_cache: dict[str, urllib.robotparser.RobotFileParser] = {}
        self.domain_locks: dict[str, asyncio.Lock] = {}
        self.last_request_time: dict[str, float] = {}

        # Base rate limits (delay between requests)
        self.default_delay = 3.0

    async def _get_robots_parser(self, url: str) -> urllib.robotparser.RobotFileParser:
        parsed = urlparse(url)
        domain = f"{parsed.scheme}://{parsed.netloc}"
        if domain not in self.robots_cache:
            robots_url = f"{domain}/robots.txt"
            parser = urllib.robotparser.RobotFileParser()
            try:
                # Fetch robots.txt (ignoring robots for the robots.txt fetch)
                resp = await self.client.get(robots_url, timeout=10.0)
                if resp.status_code == 200:
                    parser.parse(resp.text.splitlines())
                else:
                    parser.allow_all = True
            except Exception:
                parser.allow_all = True
            self.robots_cache[domain] = parser
        return self.robots_cache[domain]

    async def can_fetch(self, url: str) -> bool:
        parser = await self._get_robots_parser(url)
        if hasattr(parser, 'allow_all') and parser.allow_all:
            return True
        return parser.can_fetch(self.user_agent, url)

    async def request(self, method: str, url: str, check_robots: bool = True, **kwargs) -> httpx.Response:
        parsed = urlparse(url)
        domain = parsed.netloc

        if domain not in self.domain_locks:
            self.domain_locks[domain] = asyncio.Lock()

        async with self.domain_locks[domain]:
            if check_robots and not await self.can_fetch(url):
                raise Exception(f"robots.txt disallows fetching {url}")

            now = asyncio.get_event_loop().time()
            last_time = self.last_request_time.get(domain, 0)
            elapsed = now - last_time
            if elapsed < self.default_delay:
                await asyncio.sleep(self.default_delay - elapsed)

            self.last_request_time[domain] = asyncio.get_event_loop().time()

            # Simple exponential backoff on 429/5xx
            retries = 3
            backoff = 2.0
            resp = None

            for attempt in range(retries):
                try:
                    resp = await self.client.request(method, url, **kwargs)
                    if resp.status_code in (429, 500, 502, 503, 504):
                        logger.warning(f"Got {resp.status_code} for {url}, retrying in {backoff}s...")
                        await asyncio.sleep(backoff)
                        backoff *= 2
                        continue
                    return resp
                except httpx.RequestError as exc:
                    if attempt == retries - 1:
                        raise
                    logger.warning(f"Request error for {url}: {exc}, retrying in {backoff}s...")
                    await asyncio.sleep(backoff)
                    backoff *= 2

            # fallback if exhausted (should not reach here unless all retries return 429/5xx)
            if resp is not None:
                return resp
            raise Exception(f"Failed to fetch {url} after {retries} retries")

    async def get(self, url: str, check_robots: bool = True, **kwargs) -> httpx.Response:
        return await self.request("GET", url, check_robots=check_robots, **kwargs)

    async def post(self, url: str, check_robots: bool = True, **kwargs) -> httpx.Response:
        return await self.request("POST", url, check_robots=check_robots, **kwargs)

    async def close(self):
        await self.client.aclose()
