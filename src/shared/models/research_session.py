from datetime import datetime

from pydantic import BaseModel


class TopicSuggestion(BaseModel):
    title: str
    rationale: str


class ResearchSession(BaseModel):
    """OperationsDB record — one document per completed Research Session."""

    session_id: str
    topic: str
    covered: str
    gaps: str
    suggestions: list[TopicSuggestion]
    chosen_index: int
    chosen_title: str
    continuation: str = ""
    primer: str = ""
    picked_url: str = ""
    created_notes: list[str] = []
    started_at: datetime
    completed_at: datetime
