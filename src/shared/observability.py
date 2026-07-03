import os

from shared.config import PipelineConfig


def configure_langsmith(config: PipelineConfig) -> None:
    """Propagates LangSmith settings from `.env` into the process environment.

    pydantic-settings reads `.env` into the Settings object only — it never touches
    `os.environ`. LangChain's tracer reads `LANGSMITH_*` directly from `os.environ`,
    so these need to be pushed in explicitly, before any LLM or graph call is made.
    """
    if not config.langsmith_tracing:
        os.environ["LANGSMITH_TRACING"] = "false"
        return

    os.environ["LANGSMITH_TRACING"] = "true"
    os.environ["LANGSMITH_API_KEY"] = config.langsmith_api_key
    os.environ["LANGSMITH_PROJECT"] = config.langsmith_project
    if config.langsmith_endpoint:
        os.environ["LANGSMITH_ENDPOINT"] = config.langsmith_endpoint
