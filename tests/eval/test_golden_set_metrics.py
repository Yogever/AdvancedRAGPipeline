import pytest

from eval.runner import load_golden_set, run_retrieval_eval
from rag.config import RAGServiceConfig
from shared.retriever import build_retriever

_RECALL_AT_5_FLOOR = 0.8


@pytest.mark.live
def test_golden_set_retrieval_metrics():
    golden_set = load_golden_set()
    config = RAGServiceConfig()
    retriever = build_retriever(config, config.top_k)

    metrics = run_retrieval_eval(golden_set, retriever)

    print("\nRetrieval metrics over golden_set.json:")
    for key, value in metrics.items():
        print(f"  {key}: {value:.3f}")

    assert metrics["recall@5"] >= _RECALL_AT_5_FLOOR, (
        f"recall@5 dropped to {metrics['recall@5']:.3f} (floor {_RECALL_AT_5_FLOOR}) — "
        "check whether retrieval, chunking, or the collection itself regressed."
    )
