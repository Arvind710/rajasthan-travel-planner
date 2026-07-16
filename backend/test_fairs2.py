import asyncio

import httpx
from bs4 import BeautifulSoup


async def test():
    url = "https://www.tourism.rajasthan.gov.in/content/rajasthan-tourism/en/experience/fairs-and-festivals.html"
    async with httpx.AsyncClient(follow_redirects=True) as client:
        resp = await client.get(url)
        soup = BeautifulSoup(resp.text, "html.parser")

        for heading in soup.find_all(['h2', 'h3']):
            print("Heading:", heading.text.strip())
            p = heading.find_next('p')
            if p:
                print("  Text:", p.text.strip()[:100], "...")

asyncio.run(test())
