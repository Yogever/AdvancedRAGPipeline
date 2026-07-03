import sys
import uuid

import click
from langgraph.checkpoint.mongodb import MongoDBSaver
from pymongo import MongoClient

from rag.config import RAGServiceConfig
from rag.service import RAGService
from rag.session_logger import SessionLogger
from research_assistant.config import ResearchAssistantConfig
from research_assistant.service import ResearchAssistantService
from shared.config import PipelineConfig
from shared.logging_config import configure_logging
from shared.observability import configure_langsmith
from shared.repositories.research_session_repository import ResearchSessionRepository
from shared.repositories.session_log_repository import SessionLogRepository

sys.stdout.reconfigure(encoding="utf-8")
configure_logging()
configure_langsmith(PipelineConfig())


def _build_service(config: RAGServiceConfig, agentic: bool, debug: bool, name: str | None) -> RAGService:
    db = MongoClient(config.mongodb_uri)[config.mongodb_db_name]
    session_logger = SessionLogger(SessionLogRepository(db))
    return RAGService(config, session_logger, agentic=agentic, debug=debug, name=name)


def _build_research_service(config: ResearchAssistantConfig) -> ResearchAssistantService:
    mongo_client = MongoClient(config.mongodb_uri)
    db = mongo_client[config.mongodb_db_name]
    checkpointer = MongoDBSaver(mongo_client, db_name=config.mongodb_db_name)
    repo = ResearchSessionRepository(db)
    return ResearchAssistantService(config, checkpointer, repo)


def _repl(service: RAGService) -> None:
    try:
        while True:
            mode = "Agent" if service.agentic else "Query"
            try:
                question = click.prompt(f"[{mode}] You", prompt_suffix="> ")
            except (EOFError, KeyboardInterrupt):
                click.echo("\nGoodbye.")
                break

            question = question.strip()
            if not question:
                continue
            if question.lower() in ("exit", "quit", "q"):
                click.echo("Goodbye.")
                break
            if question == "/agent":
                service.agentic = True
                click.echo("[Agent mode]\n")
                continue
            if question == "/query":
                service.agentic = False
                click.echo("[Query mode]\n")
                continue

            answer, sources = service.query(question)

            click.echo(f"\n{answer}\n")
            if sources:
                click.echo("Sources:")
                for source in sorted(sources):
                    click.echo(f"  {source}")
            click.echo()
    finally:
        service.end_session()


@click.group()
def cli():
    pass


@cli.command()
@click.option("--name", default=None, help="Name for this session. Defaults to the first prompt.")
def query(name: str | None):
    """Fixed-chain RAG: always retrieves top-k, then answers."""
    config = RAGServiceConfig()
    service = _build_service(config, agentic=False, debug=False, name=name)
    click.echo("RAG CLI ready. Ask a question about your notes, or type 'exit' to quit.\n")
    _repl(service)


@cli.command()
@click.option("--debug", is_flag=True, default=False, help="Print tool calls as they happen.")
@click.option("--name", default=None, help="Name for this session. Defaults to the first prompt.")
def agent(debug: bool, name: str | None):
    """Agentic RAG: model decides when and what to retrieve, supports multi-hop."""
    config = RAGServiceConfig()
    service = _build_service(config, agentic=True, debug=debug, name=name)
    click.echo("Agent CLI ready. The model will search your notes as needed. Type 'exit' to quit.\n")
    _repl(service)


@cli.command()
def research():
    """Suggests what to research next based on what your notes already cover."""
    config = ResearchAssistantConfig()
    service = _build_research_service(config)

    topic = click.prompt("Topic", prompt_suffix="> ")
    thread_id = str(uuid.uuid4())
    result = service.run(topic, thread_id)

    while "__interrupt__" in result:
        payload = result["__interrupt__"][0].value
        if "answer" in payload:
            click.echo(f"\n{payload['answer']}")
        else:
            click.echo(f"\nWhat you already know: {payload['covered']}")
            click.echo(f"What's missing: {payload['gaps']}")
        click.echo()
        for i, s in enumerate(payload["suggestions"], 1):
            click.echo(f"{i}. {s['title']}\n   {s['rationale']}")
        answer = click.prompt("\nPick one (or ask a question)", prompt_suffix="> ")
        result = service.resume(answer, thread_id)

    click.echo(f"\nYou picked: {result['chosen_title']}")


if __name__ == "__main__":
    cli()
