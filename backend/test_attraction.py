import asyncio

import httpx
from bs4 import BeautifulSoup


async def test():
    url = "https://www.tourism.rajasthan.gov.in/content/rajasthan-tourism/en/tourist-destinations/jaipur.html"
    async with httpx.AsyncClient(follow_redirects=True) as client:
        resp = await client.get(url)
        soup = BeautifulSoup(resp.text, "html.parser")

        # Look for the section with id="moti-doongri-ganesh-temple" or similar
        print("Finding attraction ids...")
        for div in soup.find_all(id=True):
            if 'temple' in div['id'] or 'mahal' in div['id'] or 'park' in div['id']:
                print(f"ID: {div['id']}")
                h = div.find(['h1', 'h2', 'h3', 'h4', 'h5', 'strong', 'span'])
                if h:
                    print(f"  Title: {h.text.strip()}")
                p = div.find('p')
                if p:
                    print(f"  Desc: {p.text.strip()[:100]}...")

asyncio.run(test())
