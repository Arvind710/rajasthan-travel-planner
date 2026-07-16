import os

from dotenv import load_dotenv

load_dotenv("../.env")
headers = {
    "X-RapidAPI-Key": os.getenv("RAPIDAPI_KEY"),
}

# Try searching RapidAPI for festivals
url = "https://rapidapi.com/search/indian festivals"
print("We can't easily search RapidAPI programmatically without their internal API, but we know AstrologyAPI or API Ninjas exists.")

