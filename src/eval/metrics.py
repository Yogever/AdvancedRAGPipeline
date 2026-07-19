import math

from shared.models.retrieved_chunk import RetrievedChunk


def is_relevant(chunk: RetrievedChunk, expected: list[dict]) -> bool:
    return any(chunk.source_id == item["source_id"] and item["snippet"] in chunk.content for item in expected)


def recall_at_k(retrieved: list[RetrievedChunk], expected: list[dict], k: int) -> float:
    if not expected:
        return 0.0
    top_k = retrieved[:k]
    hit_count = sum(1 for item in expected if any(is_relevant(chunk, [item]) for chunk in top_k))
    return hit_count / len(expected)


def reciprocal_rank(retrieved: list[RetrievedChunk], expected: list[dict]) -> float:
    for rank, chunk in enumerate(retrieved, start=1):
        if is_relevant(chunk, expected):
            return 1.0 / rank
    return 0.0


def ndcg_at_k(retrieved: list[RetrievedChunk], expected: list[dict], k: int) -> float:
    if not expected:
        return 0.0
    top_k = retrieved[:k]
    dcg = sum(1.0 / math.log2(rank + 1) for rank, chunk in enumerate(top_k, start=1) if is_relevant(chunk, expected))
    ideal_relevant_count = min(k, len(expected))
    idcg = sum(1.0 / math.log2(rank + 1) for rank in range(1, ideal_relevant_count + 1))
    return dcg / idcg if idcg > 0 else 0.0


def compute_retrieval_metrics(
    retrieved: list[RetrievedChunk], expected: list[dict], k_values: tuple[int, ...] = (1, 3, 5)
) -> dict[str, float]:
    metrics = {f"recall@{k}": recall_at_k(retrieved, expected, k) for k in k_values}
    metrics["mrr"] = reciprocal_rank(retrieved, expected)
    metrics[f"ndcg@{max(k_values)}"] = ndcg_at_k(retrieved, expected, max(k_values))
    return metrics


def aggregate_metrics(per_example: list[dict[str, float]]) -> dict[str, float]:
    if not per_example:
        return {}
    keys = per_example[0].keys()
    return {key: sum(m[key] for m in per_example) / len(per_example) for key in keys}
