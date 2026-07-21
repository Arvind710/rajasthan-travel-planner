"""Item #1, semantic half: prove the v_score arm actually works when
embeddings are present, and that the query-embedding gate is off by default.

Pure logic + monkeypatch -- no DB, no fixtures, and (crucially) the real
sentence-transformer is never loaded: `query_embedding_for` short-circuits on
the default-off flag, and the one enabled-path test stubs `embed_batch`.
"""

from app.agents import semantic
from app.dal.scoring import Dials, hybrid_rank


def _taste(**kw: float) -> dict[str, float]:
    return kw


def test_vscore_reorders_when_embeddings_present():
    # Two candidates identical on taste + quality; only their embedding
    # similarity to the query differs. With v_score live, the closer one wins.
    query = [1.0, 0.0]
    near = {"id": "near", "entity": "N", "embedding": [1.0, 0.0], "taste_tags": {"history": 1.0}, "base_quality": 0.5}
    far = {"id": "far", "entity": "F", "embedding": [0.0, 1.0], "taste_tags": {"history": 1.0}, "base_quality": 0.5}

    scored = hybrid_rank([far, near], query, _taste(history=1.0), Dials())
    assert [s.id for s in scored] == ["near", "far"]
    assert scored[0].score > scored[1].score


def test_vscore_inert_without_query_embedding():
    # query_embedding=None -> identical scores regardless of stored embeddings
    # (this is the default path every existing fixture was recorded under).
    a = {"id": "a", "entity": "A", "embedding": [1.0, 0.0], "taste_tags": {"history": 1.0}, "base_quality": 0.5}
    b = {"id": "b", "entity": "B", "embedding": [0.0, 1.0], "taste_tags": {"history": 1.0}, "base_quality": 0.5}
    scored = hybrid_rank([a, b], None, _taste(history=1.0), Dials())
    assert scored[0].score == scored[1].score


def test_vscore_inert_when_candidate_embedding_missing():
    # A candidate with no stored embedding contributes zero v_score even with a
    # query present -- so a partially-embedded KB degrades gracefully.
    query = [1.0, 0.0]
    a = {"id": "a", "entity": "A", "embedding": None, "taste_tags": {"history": 1.0}, "base_quality": 0.5}
    b = {"id": "b", "entity": "B", "embedding": None, "taste_tags": {"history": 1.0}, "base_quality": 0.5}
    scored = hybrid_rank([a, b], query, _taste(history=1.0), Dials())
    assert scored[0].score == scored[1].score


def test_build_semantic_query_is_grounded():
    q = semantic.build_semantic_query(
        "accommodation", taste_vector=_taste(history=0.6, photography=0.4), dials=Dials(), budget_style="luxury"
    )
    assert "history" in q and "photography" in q
    assert "luxury" in q
    assert "accommodation" in q


def test_build_semantic_query_handles_empty_taste():
    q = semantic.build_semantic_query("dining", taste_vector={}, dials=Dials())
    assert "no strong stated preference" in q


def test_query_embedding_off_by_default(monkeypatch):
    monkeypatch.setattr(semantic.settings, "ENABLE_SEMANTIC_RANKING", False)
    # Must NOT import/load the model when disabled.
    assert semantic.query_embedding_for("anything") is None


def test_query_embedding_when_enabled(monkeypatch):
    monkeypatch.setattr(semantic.settings, "ENABLE_SEMANTIC_RANKING", True)
    monkeypatch.setattr("app.dal.embeddings.embed_batch", lambda texts: [[0.1, 0.2, 0.3] for _ in texts])
    assert semantic.query_embedding_for("a history-loving traveller") == [0.1, 0.2, 0.3]


def test_query_embedding_empty_text_returns_none(monkeypatch):
    monkeypatch.setattr(semantic.settings, "ENABLE_SEMANTIC_RANKING", True)
    assert semantic.query_embedding_for("") is None


def test_query_embedding_swallows_failure(monkeypatch):
    monkeypatch.setattr(semantic.settings, "ENABLE_SEMANTIC_RANKING", True)

    def _boom(_texts):
        raise RuntimeError("model unavailable")

    monkeypatch.setattr("app.dal.embeddings.embed_batch", _boom)
    assert semantic.query_embedding_for("x") is None  # degrades, never raises
