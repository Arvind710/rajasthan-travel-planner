import asyncio

import httpx
from bs4 import BeautifulSoup


async def test():
    async with httpx.AsyncClient() as client:
        resp = await client.get("https://www.tourism.rajasthan.gov.in/")
        soup = BeautifulSoup(resp.text, "html.parser")

        # Find the a tag with "Experience"
        for a in soup.find_all('a'):
            text = a.text.strip().lower()
            if "experience" in text:
                print("Found Experience link:", a.text.strip(), a.get('href'))
                # If it's a dropdown, look at its siblings or parents
                parent = a.parent
                if parent:
                    print("Parent list items:")
                    for li in parent.find_all('li'):
                        sub_a = li.find('a')
                        if sub_a:
                            print(" - ", sub_a.text.strip(), sub_a.get('href'))

asyncio.run(test())
