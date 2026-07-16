import json
import urllib.request

url = "https://gutendex.com/books/?search=Annals%20and%20Antiquities%20of%20Rajasthan"
req = urllib.request.urlopen(url)
data = json.loads(req.read())
for r in data.get('results', []):
    print("ID:", r['id'], "Title:", r['title'])
