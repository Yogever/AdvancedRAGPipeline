"""Pure composition of Research Scaffold files — no LLM, no I/O.

A Research Scaffold is a folder of Research Notes: one index note plus one
note per Subtopic. Notes are workbooks (orientation, guiding questions,
curated links), deliberately thin so the vault keeps reflecting what the
user actually knows (see docs/plans/research-continuations.md).
"""

import re
from datetime import date

_SUBTOPIC_PATTERN = re.compile(
    r"TITLE:\s*(?P<title>.*?)FOCUS:\s*(?P<focus>.*?)QUESTIONS:\s*(?P<questions>.*?)(?=TITLE:|\Z)",
    re.DOTALL,
)

_MARKUP_CHARS = " \t\r\n<>/"

# Characters invalid in file paths (Windows) or in Obsidian wiki-links.
_UNSAFE_NAME_CHARS = re.compile(r'[\\/:*?"<>|#^\[\]]')


def _clean_field(text: str) -> str:
    return text.strip(_MARKUP_CHARS)


def sanitize_name(name: str) -> str:
    """Make a topic/subtopic title safe to use as a vault file or folder name."""
    cleaned = _UNSAFE_NAME_CHARS.sub("", name).strip().rstrip(".")
    return re.sub(r"\s+", " ", cleaned) or "Untitled"


def parse_subtopics(text: str) -> list[dict]:
    """Parse the LLM's TITLE/FOCUS/QUESTIONS blocks into subtopic dicts."""
    subtopics = []
    for match in _SUBTOPIC_PATTERN.finditer(text):
        title = _clean_field(match.group("title"))
        focus = _clean_field(match.group("focus"))
        questions = [
            _clean_field(line).lstrip("-*0123456789. ")
            for line in match.group("questions").strip().splitlines()
            if _clean_field(line)
        ]
        if title:
            subtopics.append({"title": title, "focus": focus, "questions": questions})
    return subtopics


def compose_note(topic: str, subtopic: dict, links: list[dict]) -> str:
    """One Research Note: frontmatter, orientation, guiding questions, links."""
    lines = [
        "---",
        "source: research-assistant",
        "status: unread",
        f"topic: {topic}",
        f"created: {date.today().isoformat()}",
        "---",
        "",
        f"# {subtopic['title']}",
        "",
        subtopic.get("focus", ""),
        "",
        "## Guiding questions",
        "",
    ]
    lines += [f"- [ ] {q}" for q in subtopic.get("questions", [])] or ["- [ ] "]
    lines += ["", "## Reading", ""]
    lines += [f"- [{link['title']}]({link['url']})" for link in links] or ["- "]
    lines += ["", "## My notes", "", ""]
    return "\n".join(lines)


def compose_index(topic: str, note_names: list[str]) -> str:
    """The scaffold's index note, linking every Research Note."""
    lines = [
        "---",
        "source: research-assistant",
        f"created: {date.today().isoformat()}",
        "---",
        "",
        f"# {topic}",
        "",
        "Research scaffold — one note per subtopic. Work through them and fill in 'My notes'.",
        "",
    ]
    lines += [f"- [[{name}]]" for name in note_names]
    lines.append("")
    return "\n".join(lines)


def build_scaffold_files(
    scaffold_root: str, topic: str, subtopics: list[dict], links_by_subtopic: list[list[dict]]
) -> dict[str, str]:
    """Map vault-relative path → markdown content for a full Research Scaffold."""
    folder_name = sanitize_name(topic)
    folder = f"{scaffold_root}/{folder_name}"

    files: dict[str, str] = {}
    note_names = []
    taken = {folder_name}  # the index note claims the folder's name
    for subtopic, links in zip(subtopics, links_by_subtopic):
        note_name = base_name = sanitize_name(subtopic["title"])
        counter = 2
        while note_name in taken:
            note_name = f"{base_name} {counter}"
            counter += 1
        taken.add(note_name)
        note_names.append(note_name)
        files[f"{folder}/{note_name}.md"] = compose_note(topic, subtopic, links)

    files[f"{folder}/{folder_name}.md"] = compose_index(topic, note_names)
    return files
