from app.dal.scoring import Dials, Scored, hybrid_rank


def rank(candidates: list[dict], query_embedding: list[float] | None, taste_vector: dict[str, float], dials: Dials | None = None) -> list[Scored]:
    """
    Ranks candidates using deterministic scoring logic.
    """
    if dials is None:
        dials = Dials()
    return hybrid_rank(candidates, query_embedding, taste_vector, dials)
