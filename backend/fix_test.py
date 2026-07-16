import re

with open('tests/test_p2_05_defunct.py', 'r') as f:
    content = f.read()

# Fix the duplicate keys
content = re.sub(r'"name": "Unique Fort A",\n\s*"source_url": "http://defunct_source/a",\n\s*"fetched_at": datetime.now\(timezone.utc\),\n\s*"kind": "monument",\n\s*"name": "Apple Fort",', '"name": "Apple Fort",', content)

# Replace all remaining Unique Forts with fruits
content = content.replace('"name": "Unique Fort A"', '"name": "Apple Fort"')
content = content.replace('"name": "Unique Fort B"', '"name": "Banana Fort"')
content = content.replace('"name": "Unique Fort C"', '"name": "Cherry Fort"')
content = content.replace('"name": "Unique Fort D"', '"name": "Date Fort"')

with open('tests/test_p2_05_defunct.py', 'w') as f:
    f.write(content)
