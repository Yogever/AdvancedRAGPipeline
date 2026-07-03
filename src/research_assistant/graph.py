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
from research_assistant.obsidian_notes import ObsidianNotesClient
from research_assistant.scaffold import build_scaffold_files, parse_subtopics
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
    continuation: str
    primer: str
    reading_list: list[dict]
    picked_url: str
    subtopics: list[dict]
    created_notes: list[str]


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


_CONTINUATION_ROUTES = {
    "1": ("primer", "generate_primer"),
    "primer": ("primer", "generate_primer"),
    "2": ("reading_list", "find_reading"),
    "reading": ("reading_list", "find_reading"),
    "web": ("reading_list", "find_reading"),
    "3": ("scaffold", "create_scaffold"),
    "notes": ("scaffold", "create_scaffold"),
    "obsidian": ("scaffold", "create_scaffold"),
    "4": ("done", END),
    "done": ("done", END),
}


def parse_continuation_choice(answer) -> tuple[str, str] | None:
    """Map the user's raw continuation answer to (continuation, goto), or None."""
    return _CONTINUATION_ROUTES.get(str(answer).strip().lower())


def _run_tool_loop(llm_with_tools, tool, messages: list, max_iterations: int):
    """Invoke the LLM, executing any tool calls, until it answers in plain text."""
    response = None
    for _ in range(max_iterations):
        response = llm_with_tools.invoke(messages)
        messages.append(response)
        if not response.tool_calls:
            break
        for tc in response.tool_calls:
            result = tool.invoke(tc["args"])
            messages.append(ToolMessage(content=str(result), tool_call_id=tc["id"]))
    return response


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

    def make_web_search(max_results: int) -> TavilySearch:
        return TavilySearch(
            max_results=max_results,
            api_wrapper=TavilySearchAPIWrapper(tavily_api_key=config.tavily_api_key),
        )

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
        web_search = make_web_search(max_results=5)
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

        response = _run_tool_loop(bound_llm, web_search, messages, config.max_suggestion_iterations)
        raw = response.content if response else ""
        suggestions = _parse_suggestions(raw)
        if not suggestions:
            suggestions = [{"title": "See details below", "rationale": raw.strip() or "No suggestions were generated."}]
        return {"suggestions": suggestions}

    def human_choice(state: ResearchState) -> Command[Literal["answer_question", "choose_continuation"]]:
        suggestions = state["suggestions"]
        prompt = {
            "kind": "pick_suggestion",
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
                goto="choose_continuation",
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

    def choose_continuation(
        state: ResearchState,
    ) -> Command[Literal["generate_primer", "find_reading", "create_scaffold", "__end__"]]:
        payload = {"kind": "continuation", "chosen_title": state["chosen_title"]}
        answer = interrupt(payload)
        route = parse_continuation_choice(answer)
        while route is None:
            answer = interrupt({**payload, "error": "Please pick 1-4."})
            route = parse_continuation_choice(answer)
        continuation, goto = route
        return Command(update={"continuation": continuation}, goto=goto)

    def generate_primer(state: ResearchState) -> dict:
        web_search = make_web_search(max_results=5)
        bound_llm = llm.bind_tools([web_search])
        messages = [
            SystemMessage(
                "You are a research assistant writing a first orientation on a topic "
                "the user knows nothing about yet. You have a web_search tool — use it "
                "if you need current or niche information, otherwise rely on your own "
                "knowledge."
            ),
            HumanMessage(
                f"The user decided to study: {state['chosen_title']}\n"
                f"(part of their broader interest in: {state['topic']})\n\n"
                "Write a primer with: what it is (2-3 sentences), why it matters, "
                "3-5 key concepts each with a one-line explanation, and where to start. "
                "Use plain text with simple section headers, no markup."
            ),
        ]
        response = _run_tool_loop(bound_llm, web_search, messages, config.max_suggestion_iterations)
        primer = _clean_field(response.content) if response else ""
        return {"primer": primer or "No primer could be generated."}

    def find_reading(state: ResearchState) -> dict:
        web_search = make_web_search(max_results=config.reading_list_size)
        result = web_search.invoke({"query": state["chosen_title"]})
        reading_list = [
            {
                "title": item.get("title", item["url"]),
                "url": item["url"],
                "snippet": item.get("content", "")[:200],
            }
            for item in result.get("results", [])
            if item.get("url")
        ]
        if not reading_list:
            return {"reading_list": [], "picked_url": ""}

        payload = {"kind": "reading_list", "chosen_title": state["chosen_title"], "reading_list": reading_list}
        answer = interrupt(payload)
        while True:
            try:
                index = int(answer) - 1
            except (TypeError, ValueError):
                index = -1
            if 0 <= index < len(reading_list):
                break
            answer = interrupt({**payload, "error": f"Please pick 1-{len(reading_list)}."})
        return {"reading_list": reading_list, "picked_url": reading_list[index]["url"]}

    def create_scaffold(state: ResearchState) -> dict:
        response = llm.invoke(
            [
                SystemMessage(
                    "You are a research assistant breaking a study topic into subtopics."
                ),
                HumanMessage(
                    f"The user is going to study: {state['chosen_title']}\n"
                    f"(part of their broader interest in: {state['topic']}; "
                    f"known gaps: {state['gaps']})\n\n"
                    f"Break it into exactly {config.num_subtopics} subtopics that together "
                    "cover the topic. Reply with one block per subtopic, in EXACTLY this "
                    "format, nothing else:\n"
                    "TITLE: <short subtopic title>\n"
                    "FOCUS: <one sentence on what this subtopic covers>\n"
                    "QUESTIONS: <3 guiding questions, one per line>"
                ),
            ]
        )
        subtopics = parse_subtopics(response.content)
        if not subtopics:
            subtopics = [
                {
                    "title": state["chosen_title"],
                    "focus": "Cover the topic end to end.",
                    "questions": [],
                }
            ]

        web_search = make_web_search(max_results=3)
        links_by_subtopic = []
        for subtopic in subtopics:
            result = web_search.invoke({"query": f"{state['chosen_title']} {subtopic['title']}"})
            links_by_subtopic.append(
                [
                    {"title": item.get("title", item["url"]), "url": item["url"]}
                    for item in result.get("results", [])
                    if item.get("url")
                ]
            )

        files = build_scaffold_files(
            config.scaffold_root, state["chosen_title"], subtopics, links_by_subtopic
        )
        notes_client = ObsidianNotesClient(config.obsidian_mcp_url, config.obsidian_api_key)
        created = notes_client.create_notes(files)
        return {"subtopics": subtopics, "created_notes": created}

    return (
        StateGraph(ResearchState)
        .add_node("check_knowledge", check_knowledge)
        .add_node("suggest_topics", suggest_topics)
        .add_node("human_choice", human_choice)
        .add_node("answer_question", answer_question)
        .add_node("choose_continuation", choose_continuation)
        .add_node("generate_primer", generate_primer)
        .add_node("find_reading", find_reading)
        .add_node("create_scaffold", create_scaffold)
        .add_edge(START, "check_knowledge")
        .add_edge("check_knowledge", "suggest_topics")
        .add_edge("suggest_topics", "human_choice")
        .add_edge("answer_question", "human_choice")
        .add_edge("generate_primer", END)
        .add_edge("find_reading", END)
        .add_edge("create_scaffold", END)
        .compile(checkpointer=checkpointer)
    )
