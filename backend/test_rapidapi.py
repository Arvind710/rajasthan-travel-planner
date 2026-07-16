import asyncio
import os

import httpx
from dotenv import load_dotenv

load_dotenv()
api_key = os.environ.get("RAPIDAPI_KEY")

async def test():
    headers = {
        "x-rapidapi-host": "project-gutenberg-free-books-api1.p.rapidapi.com",
        "x-rapidapi-key": api_key
    }
    async with httpx.AsyncClient() as client:
        # Search for the book
        print("Searching for James Tod's book...")
        resp = await client.get(
            "https://project-gutenberg-free-books-api1.p.rapidapi.com/books?author=tod&search=rajasthan",
            headers=headers
        )
        print("Search status:", resp.status_code)
        if resp.status_code == 200:
            data = resp.json()
            if isinstance(data, list):
                books = data
            else:
                books = data.get("results", data.get("books", []))
            for b in books[:3]:
                print(f"ID: {b.get('id')} - Title: {b.get('title')}")

            if books:
                first_id = books[0].get('id')
                print(f"Fetching text for book {first_id}...")
                resp2 = await client.get(
                    f"https://project-gutenberg-free-books-api1.p.rapidapi.com/books/{first_id}/text?cleaning_mode=super",
                    headers=headers
                )
                print("Text fetch status:", resp2.status_code)
                if resp2.status_code == 200:
                    text_data = resp2.json()
                    text = text_data.get("text", "")
                    print("Text length:", len(text))
                    print("Sample:", text[500:800])
        else:
            print("Response:", resp.text)

asyncio.run(test())
