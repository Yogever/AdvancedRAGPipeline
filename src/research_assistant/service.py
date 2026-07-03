from datetime import datetime, timezone

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.types import Command

from research_assistant.config import ResearchAssistantConfig
from research_assistant.graph import build_graph
from shared.models.research_session import ResearchSession, TopicSuggestion
from shared.repositories.research_session_repository import ResearchSessionRepository


class ResearchAssistantService:
    def __init__(
        self,
        config: ResearchAssistantConfig,
        checkpointer: BaseCheckpointSaver,
        repo: ResearchSessionRepository,
    ):
        self._graph = build_graph(config, checkpointer)
        self._repo = repo
        self._started_at: dict[str, datetime] = {}

    def run(self, topic: str, thread_id: str) -> dict:
        self._started_at[thread_id] = datetime.now(timezone.utc)
        result = self._graph.invoke(
            {
                "topic": topic,
                "covered": "",
                "gaps": "",
                "suggestions": [],
                "pending_question": "",
                "followup_answer": "",
                "chosen_index": -1,
                "chosen_title": "",
                "continuation": "",
                "primer": "",
                "reading_list": [],
                "picked_url": "",
                "subtopics": [],
                "created_notes": [],
            },
            self._trace_config(thread_id),
        )
        return self._finalize(thread_id, result)

    def resume(self, answer: str, thread_id: str) -> dict:
        result = self._graph.invoke(
            Command(resume=answer),
            self._trace_config(thread_id),
        )
        return self._finalize(thread_id, result)

    def _trace_config(self, thread_id: str) -> dict:
        return {
            "configurable": {"thread_id": thread_id},
            "tags": [thread_id],
            "metadata": {"thread_id": thread_id},
        }

    def _finalize(self, thread_id: str, result: dict) -> dict:
        if "__interrupt__" in result:
            return result

        session = ResearchSession(
            session_id=thread_id,
            topic=result["topic"],
            covered=result["covered"],
            gaps=result["gaps"],
            suggestions=[TopicSuggestion(**s) for s in result["suggestions"]],
            chosen_index=result["chosen_index"],
            chosen_title=result["chosen_title"],
            continuation=result.get("continuation", ""),
            primer=result.get("primer", ""),
            picked_url=result.get("picked_url", ""),
            created_notes=result.get("created_notes", []),
            started_at=self._started_at.pop(thread_id, datetime.now(timezone.utc)),
            completed_at=datetime.now(timezone.utc),
        )
        self._repo.save(session)
        return result
