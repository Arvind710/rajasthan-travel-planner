import asyncio

import httpx


async def test():
    async with httpx.AsyncClient() as client:
        resp = await client.get("https://www.gutenberg.org/files/70831/70831-0.txt", follow_redirects=True)
        print("Status:", resp.status_code)
        print("Length:", len(resp.text))
        print("Content sample:")
        print(repr(resp.text[:500]))

        # Test split
        paras = resp.text.split("\n\n")
        print("Split on \n\n:", len(paras))

        paras2 = resp.text.split("\r\n\r\n")
        print("Split on \r\n\r\n:", len(paras2))

        # Let's see if we find Mewar
        mewar_count = resp.text.count("Mewar")
        print("Mewar count:", mewar_count)

asyncio.run(test())
