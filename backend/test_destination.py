import asyncio

import httpx
from bs4 import BeautifulSoup


async def test():
    url = "https://www.tourism.rajasthan.gov.in/content/rajasthan-tourism/en/tourist-destinations/jaipur.html"
    async with httpx.AsyncClient(follow_redirects=True) as client:
        resp = await client.get(url)
        soup = BeautifulSoup(resp.text, "html.parser")

        # Usually attractions are h2/h3 followed by p
        print("--- ATTRACTIONS IN JAIPUR ---")
        for heading in soup.find_all(['h2', 'h3']):
            title = heading.text.strip()
            if not title or "Nodal Officer" in title or "Subscription" in title:
                continue
            p = heading.find_next('p')
            print(f"Title: {title}")
            if p:
                print(f"Desc: {p.text.strip()[:100]}...")
            print()

asyncio.run(test())
