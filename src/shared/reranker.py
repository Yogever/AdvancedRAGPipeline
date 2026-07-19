from langchain_classic.retrievers import ContextualCompressionRetriever
from langchain_classic.retrievers.document_compressors import CrossEncoderReranker
from langchain_core.cross_encoders import BaseCrossEncoder
from langchain_core.retrievers import BaseRetriever
from sentence_transformers import CrossEncoder

from shared.config import PipelineConfig


class SentenceTransformerCrossEncoder(BaseCrossEncoder):
    def __init__(self, model_name: str):
        self._model = CrossEncoder(model_name)

    def score(self, text_pairs: list[tuple[str, str]]) -> list[float]:
        return self._model.predict(text_pairs).tolist()


def wrap_with_reranking(
    base_retriever: BaseRetriever, config: PipelineConfig, k: int
) -> ContextualCompressionRetriever:
    cross_encoder = SentenceTransformerCrossEncoder(config.rerank_model_id)
    reranker = CrossEncoderReranker(model=cross_encoder, top_n=k)
    return ContextualCompressionRetriever(base_compressor=reranker, base_retriever=base_retriever)
