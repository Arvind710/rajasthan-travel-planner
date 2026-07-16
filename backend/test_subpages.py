import asyncio

import httpx
from bs4 import BeautifulSoup


async def test():
    urls = [
        "https://www.tourism.rajasthan.gov.in/content/rajasthan-tourism/en/experience/fairs-and-festivals.html",
        "https://www.tourism.rajasthan.gov.in/content/rajasthan-tourism/en/experience/adventure.html"
    ]
    async with httpx.AsyncClient() as client:
        for url in urls:
            print(f"--- Fetching {url} ---")
            resp = await client.get(url)
            soup = BeautifulSoup(resp.text, "html.parser")

            # Find things that look like cards or items
            # Usually they are in divs with classes like 'card', 'item', 'box', or h2/h3 tags
            for heading in soup.find_all(['h2', 'h3']):
                print("Heading:", heading.text.strip())
                # see if there is a paragraph near it
                p = heading.find_next('p')
                if p:
                    print("  Text:", p.text.strip()[:100], "...")

asyncio.run(test())
