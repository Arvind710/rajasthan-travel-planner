---
tier: GROQ_70B
max_output_tokens: 150
output_schema: app.llm.ingestion_schemas.ExtractTastesResult
description: Extracts taste tags (from a fixed vocabulary) from a piece of scraped travel text, used during offline KB enrichment.
---
Extract relevant travel taste tags from the following text.

Text: "{{ text }}"

Valid tags: {{ valid_tags | join(", ") }}

Respond with ONLY a JSON object with a single key "tags" containing a list of
strings, using only tags from the valid tags list that genuinely apply.
{"tags": ["<tag>", "..."]}
