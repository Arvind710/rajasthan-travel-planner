---
tier: GROQ_70B
max_output_tokens: 150
output_schema: app.llm.ingestion_schemas.RewriteProseResult
description: Rewrites a scraped travel description into engaging, concise prose during offline KB enrichment.
---
Rewrite the following travel description to be engaging, concise, and
inspiring. Keep it under 50 words.

Text: "{{ text }}"

Respond with ONLY a JSON object: {"text": "<rewritten text>"}
