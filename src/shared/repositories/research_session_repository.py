from pymongo.database import Database

from shared.models.research_session import ResearchSession


class ResearchSessionRepository:
    COLLECTION = "research_sessions"

    def __init__(self, db: Database):
        self._col = db[self.COLLECTION]

    def save(self, session: ResearchSession) -> None:
        self._col.insert_one(session.model_dump(mode="json"))
