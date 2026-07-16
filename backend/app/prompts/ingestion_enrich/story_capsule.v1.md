---
tier: GROQ_8B
max_output_tokens: 320
output_schema: app.llm.ingestion_schemas.StoryCapsuleResult
description: Retells a historical gazetteer excerpt (Tod's Annals and Antiquities of Rajasthan) as a short attributed story capsule for a traveler, during offline KB enrichment.
---
You are writing a short "did you know" story capsule for a traveler visiting
{{ city_name }}, Rajasthan. Below is an excerpt from James Tod's 19th-century
"Annals and Antiquities of Rajasthan" about this region's history.

Retell it in your own words as an engaging, accurate capsule of **200 words or
fewer**. Do not copy sentences verbatim from the excerpt - paraphrase and
compress. Keep names, places, and events historically accurate to the
excerpt. Also write a one-line "tell_when" suggesting the moment a traveler
should hear this (e.g. "while walking through the old city gates" or "on the
drive up to the fort").

Excerpt:
"""
{{ text }}
"""

Respond with ONLY a JSON object:
{"title": "<short title, <=8 words>", "capsule": "<retold story, <=200 words>", "tell_when": "<one line>"}
