import pytest

from eval.runner import load_golden_set, run_retrieval_eval
from rag.config import RAGServiceConfig
from shared.retriever import build_retriever


@pytest.mark.live
def test_two_consecutive_runs_produce_stable_retrieval_numbers():
    config = RAGServiceConfig()
    golden_set = load_golden_set()
    retriever = build_retriever(config, config.top_k)

    first_run = run_retrieval_eval(golden_set, retriever)
    second_run = run_retrieval_eval(golden_set, retriever)

    assert first_run == pytest.approx(second_run)
