import asyncio

import httpx
from bs4 import BeautifulSoup


async def test():
    async with httpx.AsyncClient() as client:
        resp = await client.get("https://www.tourism.rajasthan.gov.in/")
        soup = BeautifulSoup(resp.text, "html.parser")

        modal = soup.find(id="modal-one")
        if modal:
            print("Found modal-one!")
            print(modal.text.strip()[:500])
            print("Tags inside modal-one:")
            for tag in modal.find_all(['h1', 'h2', 'h3', 'h4', 'a', 'p']):
                print(tag.name, tag.text.strip(), tag.get('href', ''))
        else:
            print("modal-one not found. Searching for 'modal' classes:")
            for m in soup.find_all(class_=lambda c: c and 'modal' in c):
                print(m.name, m.get('id'), m.get('class'))

asyncio.run(test())
