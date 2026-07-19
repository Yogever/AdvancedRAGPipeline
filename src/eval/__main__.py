import click

from eval.report import write_report
from eval.runner import load_golden_set, run_retrieval_eval
from rag.config import RAGServiceConfig
from shared.retriever import build_retriever


@click.group()
def cli():
    pass


@cli.command()
@click.option("--rerank/--no-rerank", default=None, help="Override rerank_enabled for this run.")
def run(rerank: bool | None):
    """Run the golden set through retrieval, print metrics, and write a report."""
    config = RAGServiceConfig()
    if rerank is not None:
        config.rerank_enabled = rerank
    golden_set = load_golden_set()
    retriever = build_retriever(config, config.top_k)

    metrics = run_retrieval_eval(golden_set, retriever)

    click.echo("Retrieval metrics:")
    for key, value in metrics.items():
        click.echo(f"  {key}: {value:.3f}")

    report_path = write_report(metrics, golden_set)
    click.echo(f"\nReport written to {report_path}")


if __name__ == "__main__":
    cli()
