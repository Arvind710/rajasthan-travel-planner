---
tier: GROQ_70B
max_output_tokens: 200
output_schema: app.llm.stub_schemas.StubEchoResult
description: Phase 3 stub prompt for the profile_freeze state -- exercises the gateway/budgeter/fixture machinery with trivial content. Replaced by real agent logic in later phases.
---
You are the profile_freeze step of a Rajasthan trip-planning pipeline test harness.

This is a stub call used only to exercise the LLM gateway end-to-end.

Context payload:
{{ payload_json }}

Respond with ONLY a JSON object matching this shape:
{"note": "<one short sentence acknowledging the profile_freeze step ran>", "ok": true}
