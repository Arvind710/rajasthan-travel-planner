from typing import TYPE_CHECKING, List

if TYPE_CHECKING:
    from sentence_transformers import SentenceTransformer

class EmbeddingService:
    _model: "SentenceTransformer | None" = None

    @classmethod
    def get_model(cls) -> "SentenceTransformer":
        if cls._model is None:
            from sentence_transformers import SentenceTransformer
            # CPU is fine, BAAI/bge-small-en-v1.5 is a fast 384-dim model
            cls._model = SentenceTransformer('BAAI/bge-small-en-v1.5', device='cpu')
        return cls._model

def embed_batch(texts: List[str]) -> List[List[float]]:
    """Embeds a batch of texts returning 384-dimensional vectors."""
    if not texts:
        return []
    model = EmbeddingService.get_model()
    embeddings = model.encode(texts, normalize_embeddings=True)
    return embeddings.tolist()
