import asyncio
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup


async def map_site():
    url = "https://www.tourism.rajasthan.gov.in/"
    async with httpx.AsyncClient(follow_redirects=True) as client:
        resp = await client.get(url)
        soup = BeautifulSoup(resp.text, "html.parser")

        # Usually nav is in a <nav> or a ul with class 'nav' or 'menu'
        print("--- ALL UNIQUE LINKS ON HOMEPAGE ---")
        links = set()
        for a in soup.find_all('a'):
            href = a.get('href', '')
            text = a.text.strip().replace('\n', ' ')
            if href and not href.startswith('#') and 'javascript' not in href.lower():
                full_url = urljoin(url, href)
                if 'rajasthan.gov.in' in full_url:
                    links.add((text, full_url))

        # Group by first path segment if possible
        grouped = {}
        for text, link in links:
            if not text:
                continue
            path = link.replace("https://www.tourism.rajasthan.gov.in/", "")
            cat = path.split('/')[0] if path else "home"
            if cat not in grouped:
                grouped[cat] = []
            grouped[cat].append((text, link))

        for cat, items in sorted(grouped.items()):
            print(f"\n[{cat.upper()}]")
            for t, link in items:
                print(f"  - {t}: {link}")

asyncio.run(map_site())
