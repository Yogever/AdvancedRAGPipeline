import json
from pathlib import Path

from eval.metrics import aggregate_metrics, compute_retrieval_metrics
from shared.models.retrieved_chunk import RetrievedChunk

_DEFAULT_GOLDEN_SET = Path(__file__).parents[2] / "tests" / "fixtures" / "eval" / "golden_set.json"


def load_golden_set(path: Path = _DEFAULT_GOLDEN_SET) -> list[dict]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def run_retrieval_eval(golden_set: list[dict], retriever, k_values: tuple[int, ...] = (1, 3, 5)) -> dict:
    per_example = []
    for example in golden_set:
        if example["category"] == "refusal":
            continue
        docs = retriever.invoke(example["question"])
        chunks = [RetrievedChunk.from_document(d) for d in docs]
        per_example.append(compute_retrieval_metrics(chunks, example["expected"], k_values))
    return aggregate_metrics(per_example)
