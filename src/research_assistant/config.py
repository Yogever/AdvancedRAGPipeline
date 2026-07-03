from shared.config import PipelineConfig


class ResearchAssistantConfig(PipelineConfig):
    knowledge_top_k: int = 8
    num_suggestions: int = 3
    max_suggestion_iterations: int = 5
