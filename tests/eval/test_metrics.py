from eval.metrics import (
    aggregate_metrics,
    compute_retrieval_metrics,
    is_relevant,
    ndcg_at_k,
    reciprocal_rank,
    recall_at_k,
)
from shared.models.retrieved_chunk import RetrievedChunk


def chunk(source_id: str, content: str, chunk_index: int = 0) -> RetrievedChunk:
    return RetrievedChunk(content=content, source_id=source_id, source_type="obsidian", path="", chunk_index=chunk_index)


class TestIsRelevant:
    def test_matches_source_id_and_snippet(self):
        expected = [{"source_id": "a.md", "snippet": "distinctive phrase"}]
        assert is_relevant(chunk("a.md", "some text with distinctive phrase in it"), expected)

    def test_snippet_missing_is_not_relevant(self):
        expected = [{"source_id": "a.md", "snippet": "distinctive phrase"}]
        assert not is_relevant(chunk("a.md", "unrelated content"), expected)

    def test_wrong_source_id_is_not_relevant(self):
        expected = [{"source_id": "a.md", "snippet": "distinctive phrase"}]
        assert not is_relevant(chunk("b.md", "some text with distinctive phrase in it"), expected)


class TestRecallAtK:
    def test_perfect_rank_one_hit(self):
        expected = [{"source_id": "a.md", "snippet": "snippet"}]
        retrieved = [chunk("a.md", "contains snippet here")]
        assert recall_at_k(retrieved, expected, k=1) == 1.0

    def test_relevant_chunk_missing_entirely(self):
        expected = [{"source_id": "a.md", "snippet": "snippet"}]
        retrieved = [chunk("b.md", "unrelated")]
        assert recall_at_k(retrieved, expected, k=5) == 0.0

    def test_relevant_chunk_at_rank_three(self):
        expected = [{"source_id": "a.md", "snippet": "snippet"}]
        retrieved = [chunk("b.md", "x"), chunk("c.md", "y"), chunk("a.md", "contains snippet here")]
        assert recall_at_k(retrieved, expected, k=1) == 0.0
        assert recall_at_k(retrieved, expected, k=3) == 1.0

    def test_multi_hop_partial_recall(self):
        expected = [{"source_id": "a.md", "snippet": "snippet1"}, {"source_id": "b.md", "snippet": "snippet2"}]
        retrieved = [chunk("a.md", "contains snippet1 here")]
        assert recall_at_k(retrieved, expected, k=5) == 0.5


class TestReciprocalRank:
    def test_rank_one_hit(self):
        expected = [{"source_id": "a.md", "snippet": "snippet"}]
        retrieved = [chunk("a.md", "contains snippet here")]
        assert reciprocal_rank(retrieved, expected) == 1.0

    def test_rank_three_hit(self):
        expected = [{"source_id": "a.md", "snippet": "snippet"}]
        retrieved = [chunk("b.md", "x"), chunk("c.md", "y"), chunk("a.md", "contains snippet here")]
        assert reciprocal_rank(retrieved, expected) == 1.0 / 3

    def test_no_hit(self):
        expected = [{"source_id": "a.md", "snippet": "snippet"}]
        retrieved = [chunk("b.md", "unrelated")]
        assert reciprocal_rank(retrieved, expected) == 0.0


class TestNdcgAtK:
    def test_perfect_rank_one_hit(self):
        expected = [{"source_id": "a.md", "snippet": "snippet"}]
        retrieved = [chunk("a.md", "contains snippet here")]
        assert ndcg_at_k(retrieved, expected, k=5) == 1.0

    def test_no_hit_is_zero(self):
        expected = [{"source_id": "a.md", "snippet": "snippet"}]
        retrieved = [chunk("b.md", "unrelated")]
        assert ndcg_at_k(retrieved, expected, k=5) == 0.0

    def test_later_rank_scores_lower_than_rank_one(self):
        expected = [{"source_id": "a.md", "snippet": "snippet"}]
        rank_one = [chunk("a.md", "contains snippet here")]
        rank_two = [chunk("b.md", "x"), chunk("a.md", "contains snippet here")]
        assert ndcg_at_k(rank_two, expected, k=5) < ndcg_at_k(rank_one, expected, k=5)


class TestComputeAndAggregate:
    def test_compute_retrieval_metrics_bundles_all_keys(self):
        expected = [{"source_id": "a.md", "snippet": "snippet"}]
        retrieved = [chunk("a.md", "contains snippet here")]
        metrics = compute_retrieval_metrics(retrieved, expected, k_values=(1, 3, 5))
        assert metrics == {"recall@1": 1.0, "recall@3": 1.0, "recall@5": 1.0, "mrr": 1.0, "ndcg@5": 1.0}

    def test_aggregate_averages_across_examples(self):
        per_example = [{"recall@5": 1.0, "mrr": 1.0}, {"recall@5": 0.0, "mrr": 0.0}]
        assert aggregate_metrics(per_example) == {"recall@5": 0.5, "mrr": 0.5}

    def test_aggregate_empty_list(self):
        assert aggregate_metrics([]) == {}
