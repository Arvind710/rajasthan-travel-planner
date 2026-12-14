import pytest

from ingestion.core.llm import LLMEnricher


@pytest.mark.phase2
@pytest.mark.ec("EC-E-07")
@pytest.mark.asyncio
async def test_ev_p2_07_enrichment_abort(monkeypatch):
    # The enricher refuses to start without a key; the LLM call itself is
    # mocked below, so a dummy key keeps this test offline and runnable in CI.
    monkeypatch.setenv("GROQ_API_KEY", "test-dummy-key")
    enricher = LLMEnricher()
    valid_tags = ["romantic", "luxury"]

    # Mock extract_tastes
    async def mock_extract(text, tags):
        if "fail" in text:
            return []
        elif "out-of-vocab" in text:
            # The method itself drops invalid tags, returning empty list (which counts as failure if empty)
            # or returning only valid ones. Let's return empty to simulate total rejection.
            return []
        return ["romantic"]

    monkeypatch.setattr(enricher, "extract_tastes", mock_extract)

    # 25% failure rate -> should raise ValueError
    texts = ["ok", "ok", "ok", "fail"]
    with pytest.raises(ValueError, match=">20% rejection rule"):
        await enricher.batch_enrich_tastes(texts, valid_tags)

    # <20% failure rate -> should pass
    texts = ["ok", "ok", "ok", "ok", "fail"] # 1/5 = 20% (not >20%)
    res = await enricher.batch_enrich_tastes(texts, valid_tags)
    assert len(res) == 5
