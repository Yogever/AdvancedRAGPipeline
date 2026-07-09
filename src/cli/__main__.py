import sys
import uuid
import webbrowser

import click
from langgraph.checkpoint.mongodb import MongoDBSaver
from pymongo import MongoClient

from rag.config import RAGServiceConfig
from rag.service import RAGService
from rag.session_logger import SessionLogger
from research_assistant.config import ResearchAssistantConfig
from research_assistant.obsidian_notes import ObsidianUnreachableError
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


def _prompt_pick_suggestion(payload: dict) -> str:
    if "answer" in payload:
        click.echo(f"\n{payload['answer']}")
    else:
        click.echo(f"\nWhat you already know: {payload['covered']}")
        click.echo(f"What's missing: {payload['gaps']}")
    click.echo()
    for i, s in enumerate(payload["suggestions"], 1):
        click.echo(f"{i}. {s['title']}\n   {s['rationale']}")
    return click.prompt("\nPick one (or ask a question)", prompt_suffix="> ")


def _prompt_continuation(payload: dict) -> str:
    if "error" in payload:
        click.echo(f"\n{payload['error']}")
    click.echo(f"\nYou picked: {payload['chosen_title']}. How do you want to continue?\n")
    click.echo("1. Primer — a first orientation, right here in the CLI")
    click.echo("2. Reading list — pick a web page to open in your browser")
    click.echo("3. Research notes — create a note scaffold in your Obsidian vault")
    click.echo("4. Done — just finish")
    return click.prompt("\nChoose", prompt_suffix="> ")


def _prompt_reading_pick(payload: dict) -> str:
    if "error" in payload:
        click.echo(f"\n{payload['error']}")
    click.echo(f"\nReading on {payload['chosen_title']}:\n")
    for i, item in enumerate(payload["reading_list"], 1):
        click.echo(f"{i}. {item['title']}\n   {item['url']}\n   {item['snippet']}")
    return click.prompt("\nPick a page to open", prompt_suffix="> ")


_RESEARCH_PROMPTS = {
    "pick_suggestion": _prompt_pick_suggestion,
    "continuation": _prompt_continuation,
    "reading_list": _prompt_reading_pick,
}


def _show_research_outcome(result: dict) -> None:
    continuation = result.get("continuation", "")
    if continuation == "primer":
        click.echo(f"\n{result['primer']}")
    elif continuation == "reading_list":
        if result.get("picked_url"):
            click.echo(f"\nOpening {result['picked_url']}")
            webbrowser.open(result["picked_url"])
        else:
            click.echo("\nNo web results found for that topic.")
    elif continuation == "scaffold":
        click.echo("\nCreated in your vault:")
        for path in result["created_notes"]:
            click.echo(f"  {path}")
    click.echo(f"\nHappy researching: {result['chosen_title']}")


@cli.command()
def research():
    """Suggests what to research next based on what your notes already cover."""
    config = ResearchAssistantConfig()
    service = _build_research_service(config)
    topic =' '
    while topic not in ['exit', 'quit', 'done', '']:
        topic = click.prompt("Topic", prompt_suffix="> ")
        thread_id = str(uuid.uuid4())

        try:
            result = service.run(topic, thread_id)
            while "__interrupt__" in result:
                payload = result["__interrupt__"][0].value
                prompt = _RESEARCH_PROMPTS[payload.get("kind", "pick_suggestion")]
                answer = prompt(payload)
                result = service.resume(answer, thread_id)
        except ObsidianUnreachableError as exc:
            click.echo(f"\n{exc}")
            return

        _show_research_outcome(result)
    click.echo("\nDone.")

if __name__ == "__main__":
    cli()
