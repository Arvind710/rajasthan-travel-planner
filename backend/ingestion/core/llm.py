import os

from app.llm import LLMError, ModelTier
from app.llm import call as llm_call
from app.llm.ingestion_schemas import (
    ExtractTastesResult,
    RewriteProseResult,
    StoryCapsuleResult,
)


class LLMEnricher:
    """Offline KB enrichment (taste-tag extraction, prose rewriting), routed
    through the shared app/llm gateway so budgeting, fixtures, and llm_calls
    logging apply uniformly to ingestion and plan-time agents alike."""

    def __init__(self) -> None:
        from dotenv import load_dotenv

        load_dotenv()
        if not os.environ.get("GROQ_API_KEY"):
            raise Exception("GROQ_API_KEY is not set.")

    async def extract_tastes(
        self, text: str, valid_tags: list[str], tier: ModelTier = ModelTier.GROQ_70B
    ) -> list[str]:
        try:
            result = await llm_call(
                agent="ingestion_enrich",
                prompt_id="extract_tastes",
                payload={"text": text, "valid_tags": valid_tags},
                output_schema=ExtractTastesResult,
                tier=tier,
                max_output_tokens=150,
            )
        except LLMError:
            return []
        return [t for t in result.data.tags if t in valid_tags]

    async def batch_enrich_tastes(self, texts: list[str], valid_tags: list[str]) -> list[list[str]]:
        results = []
        failures = 0
        for text in texts:
            try:
                tags = await self.extract_tastes(text, valid_tags)
                if not tags:
                    failures += 1
                results.append(tags)
            except Exception:
                failures += 1
                results.append([])

        if len(texts) > 0 and failures / len(texts) > 0.2:
            raise ValueError("Batch abort: >20% rejection rule")

        return results

    async def write_story_capsule(self, text: str, city_name: str) -> StoryCapsuleResult:
        result = await llm_call(
            agent="ingestion_enrich",
            prompt_id="story_capsule",
            payload={"text": text, "city_name": city_name},
            output_schema=StoryCapsuleResult,
            tier=ModelTier.GROQ_8B,
            max_output_tokens=320,
        )
        return result.data

    async def rewrite_prose(self, text: str) -> str:
        result = await llm_call(
            agent="ingestion_enrich",
            prompt_id="rewrite_prose",
            payload={"text": text},
            output_schema=RewriteProseResult,
            tier=ModelTier.GROQ_70B,
            max_output_tokens=150,
        )
        return result.data.text.strip()
