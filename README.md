# AI-Powered Multi-Agent Travel Planner for Rajasthan

A personalized travel designer for Rajasthan that accepts natural language input to generate deeply reasoned, data-driven itineraries. Built with a multi-agent architecture grounded in a rich, pre-ingested Knowledge Base to prevent hallucinations and offer a "well-travelled friend" perspective.

**Stack:** The project features a Next.js (App Router, Tailwind v4) frontend and a FastAPI backend orchestrating specialized agents (Groq / OpenAI) supported by a PostgreSQL/pgvector database. The two applications share a single contract using Pydantic and JSON Schema. 

**How to run locally:**
1. Generate the shared schema contract: `cd backend && uv run scripts/export_schemas.py` followed by `cd frontend && pnpm gen:types`.
2. Start the backend services (PostgreSQL + API): `docker compose -f backend/docker-compose.yml up -d` or run the FastAPI app directly with `uv run uvicorn app.main:app --reload`.
3. Start the frontend: `cd frontend && pnpm dev`.

## Contributing

Contributions are welcome! Please open an issue or submit a pull request for any improvements.

## License

This project is released under the [MIT License](LICENSE).
