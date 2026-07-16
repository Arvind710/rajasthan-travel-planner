import asyncio

import httpx
from bs4 import BeautifulSoup


async def test():
    async with httpx.AsyncClient() as client:
        resp = await client.get("https://www.tourism.rajasthan.gov.in/")
        print("Status:", resp.status_code)

        soup = BeautifulSoup(resp.text, "html.parser")
        print("Title:", soup.title.string if soup.title else "No Title")

        # Look for things that might be "Experiences"
        # Often menus or sections have the word "Experience"
        for a in soup.find_all('a', text=lambda t: t and 'experience' in t.lower()):
            print("Found link:", a.text.strip(), a.get('href'))

        print("Sections with experience in id/class:")
        for tag in soup.find_all(True):
            if any('experience' in str(c).lower() for c in tag.get('class', [])) or 'experience' in str(tag.get('id', '')).lower():
                print(tag.name, tag.get('class'), tag.get('id'))

asyncio.run(test())
