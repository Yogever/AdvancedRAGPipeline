from langchain_core.cross_encoders import BaseCrossEncoder
from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever

from shared.config import PipelineConfig
from shared.reranker import wrap_with_reranking


class FakeCrossEncoder(BaseCrossEncoder):
    """Scores each pair by a fixed content->score lookup, independent of vector-store order."""

    def __init__(self, scores_by_content: dict[str, float]):
        self._scores_by_content = scores_by_content

    def score(self, text_pairs: list[tuple[str, str]]) -> list[float]:
        return [self._scores_by_content[content] for _, content in text_pairs]


class FakeRetriever(BaseRetriever):
    docs: list[Document]

    def _get_relevant_documents(self, query: str) -> list[Document]:
        return self.docs


def make_reranking_retriever(scores_by_content: dict[str, float], docs: list[Document], k: int, monkeypatch):
    monkeypatch.setattr("shared.reranker.SentenceTransformerCrossEncoder", lambda model_name: FakeCrossEncoder(scores_by_content))
    config = PipelineConfig(rerank_model_id="unused")
    return wrap_with_reranking(FakeRetriever(docs=docs), config, k)


def test_reorders_by_cross_encoder_score(monkeypatch):
    docs = [
        Document(page_content="low relevance"),
        Document(page_content="high relevance"),
        Document(page_content="medium relevance"),
    ]
    scores = {"low relevance": 0.1, "high relevance": 0.9, "medium relevance": 0.5}

    retriever = make_reranking_retriever(scores, docs, k=3, monkeypatch=monkeypatch)
    result = retriever.invoke("some query")

    assert [doc.page_content for doc in result] == ["high relevance", "medium relevance", "low relevance"]


def test_truncates_to_top_n(monkeypatch):
    docs = [
        Document(page_content="a"),
        Document(page_content="b"),
        Document(page_content="c"),
    ]
    scores = {"a": 0.3, "b": 0.9, "c": 0.6}

    retriever = make_reranking_retriever(scores, docs, k=2, monkeypatch=monkeypatch)
    result = retriever.invoke("some query")

    assert [doc.page_content for doc in result] == ["b", "c"]


def test_empty_base_results_returns_empty(monkeypatch):
    retriever = make_reranking_retriever({}, [], k=5, monkeypatch=monkeypatch)
    assert retriever.invoke("some query") == []
