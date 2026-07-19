import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

_DEFAULT_REPORTS_DIR = Path(__file__).parents[2] / "tests" / "fixtures" / "eval" / "reports"


def _git_sha() -> str:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=True
        )
        return result.stdout.strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return "nogit"


def _git_is_dirty() -> bool:
    try:
        result = subprocess.run(["git", "status", "--porcelain"], capture_output=True, text=True, check=True)
        return bool(result.stdout.strip())
    except (subprocess.CalledProcessError, FileNotFoundError):
        return False


def write_report(
    retrieval_metrics: dict, golden_set: list[dict], reports_dir: Path = _DEFAULT_REPORTS_DIR
) -> Path:
    reports_dir = Path(reports_dir)
    reports_dir.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    git_sha = _git_sha()
    non_refusal_count = sum(1 for ex in golden_set if ex["category"] != "refusal")

    report = {
        "timestamp": timestamp,
        "git_sha": git_sha,
        "git_dirty": _git_is_dirty(),
        "golden_set_count": len(golden_set),
        "non_refusal_count": non_refusal_count,
        "retrieval_metrics": retrieval_metrics,
    }

    report_path = reports_dir / f"{git_sha}_{timestamp}.json"
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report_path
