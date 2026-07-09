from shared.config import PipelineConfig


class ResearchAssistantConfig(PipelineConfig):
    knowledge_top_k: int = 8
    num_suggestions: int = 3
    max_suggestion_iterations: int = 5
    reading_list_size: int = 5
    num_subtopics: int = 4
    scaffold_root: str = "Research"
    obsidian_mcp_url: str = "https://127.0.0.1:27124/mcp/"
    obsidian_api_key: str = ""
