import re
from typing import Literal

from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
from langchain_groq import ChatGroq
from langchain_ollama import OllamaEmbeddings
from langchain_qdrant import QdrantVectorStore
from langchain_tavily import TavilySearch
from langchain_tavily.tavily_search import TavilySearchAPIWrapper
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from typing_extensions import TypedDict

from research_assistant.config import ResearchAssistantConfig
from shared.models.retrieved_chunk import RetrievedChunk

_KNOWLEDGE_SYSTEM_PROMPT = (
    "You are a personal knowledge assistant reasoning about what a user has already studied."
)


class ResearchState(TypedDict):
    topic: str
    covered: str
    gaps: str
    suggestions: list[dict]
    pending_question: str
    followup_answer: str
    chosen_index: int
    chosen_title: str


_MARKUP_CHARS = " \t\r\n<>/"


def _clean_field(text: str) -> str:
    """Strip whitespace and the stray '<', '>', '</' tag characters gpt-oss-20b
    sometimes wraps fields in despite being asked for plain text."""
    return text.strip(_MARKUP_CHARS)


_COVERED_GAPS_PATTERN = re.compile(r"COVERED:\s*(?P<covered>.*?)GAPS:\s*(?P<gaps>.*)", re.DOTALL)


def _parse_covered_gaps(text: str) -> tuple[str, str]:
    match = _COVERED_GAPS_PATTERN.search(text)
    if not match:
        return _clean_field(text), ""
    return _clean_field(match.group("covered")), _clean_field(match.group("gaps"))


_SUGGESTION_PATTERN = re.compile(
    r"TITLE:\s*(?P<title>.*?)RATIONALE:\s*(?P<rationale>.*?)(?=TITLE:|\Z)", re.DOTALL
)


def _parse_suggestions(text: str) -> list[dict]:
    suggestions = []
    for match in _SUGGESTION_PATTERN.finditer(text):
        title = _clean_field(match.group("title"))
        rationale = _clean_field(match.group("rationale"))
        if title and rationale:
            suggestions.append({"title": title, "rationale": rationale})
    return suggestions


def build_graph(config: ResearchAssistantConfig, checkpointer: BaseCheckpointSaver):
    embeddings = OllamaEmbeddings(model=config.embedding_model_id, base_url=config.ollama_base_url)
    vectorstore = QdrantVectorStore.from_existing_collection(
        embedding=embeddings,
        collection_name=config.qdrant_collection_name,
        url=f"http://{config.qdrant_host}:{config.qdrant_port}",
        content_payload_key="content",
    )
    retriever = vectorstore.as_retriever(search_kwargs={"k": config.knowledge_top_k})
    llm = ChatGroq(model=config.groq_model_id, api_key=config.groq_api_key, temperature=0)

    def check_knowledge(state: ResearchState) -> dict:
        docs = retriever.invoke(state["topic"])
        if not docs:
            return {
                "covered": "Nothing yet",
                "gaps": "The entire topic is unexplored in your notes.",
            }

        chunks = [RetrievedChunk.from_document(doc) for doc in docs]
        context = "\n\n".join(chunk.format_for_prompt() for chunk in chunks)
        response = llm.invoke(
            [
                SystemMessage(_KNOWLEDGE_SYSTEM_PROMPT),
                HumanMessage(
                    f"Topic: {state['topic']}\n\n"
                    f"Excerpts from the user's notes:\n{context}\n\n"
                    "Based only on these excerpts, describe in two parts:\n"
                    "COVERED: what the user's notes already show they know about this topic (1-2 sentences).\n"
                    "GAPS: what a thorough treatment of this topic would normally include that these "
                    "notes don't touch on (1-2 sentences, be specific about sub-areas, not generic).\n\n"
                    "Reply in EXACTLY this format, nothing else:\n"
                    "COVERED: <...>\n"
                    "GAPS: <...>"
                ),
            ]
        )
        covered, gaps = _parse_covered_gaps(response.content)
        return {"covered": covered, "gaps": gaps}

    def suggest_topics(state: ResearchState) -> dict:
        web_search = TavilySearch(
            max_results=5,
            api_wrapper=TavilySearchAPIWrapper(tavily_api_key=config.tavily_api_key),
        )
        bound_llm = llm.bind_tools([web_search])
        messages = [
            SystemMessage(
                "You are a research assistant helping the user decide what to study next. "
                "You have a web_search tool — use it if you need current or niche information, "
                "otherwise rely on your own knowledge."
            ),
            HumanMessage(
                f"Topic: {state['topic']}\n\n"
                f"The user already knows: {state['covered']}\n"
                f"Specifically missing: {state['gaps']}\n\n"
                f"Propose exactly {config.num_suggestions} topics that directly address these gaps.\n\n"
                "Reply with one block per suggestion, in EXACTLY this format, nothing else:\n"
                "TITLE: <short title>\n"
                "RATIONALE: <one sentence naming which gap this closes>"
            ),
        ]

        response = None
        for _ in range(config.max_suggestion_iterations):
            response = bound_llm.invoke(messages)
            messages.append(response)
            if not response.tool_calls:
                break
            for tc in response.tool_calls:
                result = web_search.invoke(tc["args"])
                messages.append(ToolMessage(content=str(result), tool_call_id=tc["id"]))

        raw = response.content if response else ""
        suggestions = _parse_suggestions(raw)
        if not suggestions:
            suggestions = [{"title": "See details below", "rationale": raw.strip() or "No suggestions were generated."}]
        return {"suggestions": suggestions}

    def human_choice(state: ResearchState) -> Command[Literal["answer_question", "__end__"]]:
        suggestions = state["suggestions"]
        prompt = {
            "topic": state["topic"],
            "covered": state["covered"],
            "gaps": state["gaps"],
            "suggestions": suggestions,
        }
        if state.get("followup_answer"):
            prompt["answer"] = state["followup_answer"]

        answer = interrupt(prompt)
        try:
            index = int(answer) - 1
        except (TypeError, ValueError):
            index = -1

        if 0 <= index < len(suggestions):
            return Command(
                update={"chosen_index": index, "chosen_title": suggestions[index]["title"]},
                goto=END,
            )
        return Command(
            update={"pending_question": answer, "followup_answer": ""},
            goto="answer_question",
        )

    def answer_question(state: ResearchState) -> dict:
        suggestions = state["suggestions"]
        offered = "\n".join(f"{i + 1}. {s['title']} — {s['rationale']}" for i, s in enumerate(suggestions))
        response = llm.invoke(
            [
                SystemMessage(
                    "You are a research assistant. The user was offered topic suggestions but "
                    "asked a follow-up question instead of picking one. Answer it helpfully and "
                    "concisely using the context below, then let them pick afterward."
                ),
                HumanMessage(
                    f"Topic: {state['topic']}\n"
                    f"What they already know: {state['covered']}\n"
                    f"Known gaps: {state['gaps']}\n"
                    f"Suggestions offered:\n{offered}\n\n"
                    f"User's question: {state['pending_question']}\n\n"
                    "Answer their question in 2-4 sentences."
                ),
            ]
        )
        return {"followup_answer": response.content}

    return (
        StateGraph(ResearchState)
        .add_node("check_knowledge", check_knowledge)
        .add_node("suggest_topics", suggest_topics)
        .add_node("human_choice", human_choice)
        .add_node("answer_question", answer_question)
        .add_edge(START, "check_knowledge")
        .add_edge("check_knowledge", "suggest_topics")
        .add_edge("suggest_topics", "human_choice")
        .add_edge("answer_question", "human_choice")
        .compile(checkpointer=checkpointer)
    )
