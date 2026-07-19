import json

from eval.report import write_report

GOLDEN_SET = [
    {"category": "single_hop"},
    {"category": "single_hop"},
    {"category": "refusal"},
]


class TestWriteReport:
    def test_writes_json_file_with_expected_keys(self, tmp_path):
        metrics = {"recall@1": 0.5, "recall@3": 1.0, "recall@5": 1.0, "mrr": 0.75, "ndcg@5": 0.9}

        report_path = write_report(metrics, GOLDEN_SET, reports_dir=tmp_path)

        assert report_path.exists()
        assert report_path.parent == tmp_path
        report = json.loads(report_path.read_text(encoding="utf-8"))
        assert report["retrieval_metrics"] == metrics
        assert report["golden_set_count"] == 3
        assert report["non_refusal_count"] == 2
        assert set(report.keys()) == {
            "timestamp", "git_sha", "git_dirty", "golden_set_count", "non_refusal_count", "retrieval_metrics",
        }

    def test_filename_includes_git_sha_and_timestamp(self, tmp_path):
        report_path = write_report({}, GOLDEN_SET, reports_dir=tmp_path)
        report = json.loads(report_path.read_text(encoding="utf-8"))
        assert report_path.name == f"{report['git_sha']}_{report['timestamp']}.json"

    def test_creates_missing_reports_dir(self, tmp_path):
        nested = tmp_path / "does" / "not" / "exist"
        report_path = write_report({}, GOLDEN_SET, reports_dir=nested)
        assert report_path.exists()
