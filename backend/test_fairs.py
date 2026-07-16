import asyncio

import httpx
from bs4 import BeautifulSoup


async def test():
    url = "https://www.tourism.rajasthan.gov.in/content/rajasthan-tourism/en/experience/fairs-and-festivals.html"
    async with httpx.AsyncClient() as client:
        resp = await client.get(url)
        soup = BeautifulSoup(resp.text, "html.parser")

        # Check all headers and divs
        for tag in soup.find_all(['h1', 'h2', 'h3', 'h4', 'div']):
            if tag.name.startswith('h'):
                print(tag.name, tag.text.strip())
            elif tag.get('class') and any('text' in str(c).lower() or 'card' in str(c).lower() or 'title' in str(c).lower() for c in tag.get('class')):
                # see if it has heading inside
                h = tag.find(['h2', 'h3', 'h4'])
                if h:
                    print("Found card/title div with heading:", h.text.strip())

asyncio.run(test())
