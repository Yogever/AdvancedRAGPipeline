from research_assistant.scaffold import (
    build_scaffold_files,
    compose_index,
    compose_note,
    parse_subtopics,
    sanitize_name,
)


class TestSanitizeName:
    def test_passes_clean_names_through(self):
        assert sanitize_name("Vector Clocks") == "Vector Clocks"

    def test_strips_path_and_wikilink_characters(self):
        assert sanitize_name('CAP: "consistency" [draft] #1 <a/b>') == "CAP consistency draft 1 ab"

    def test_collapses_whitespace_and_trailing_dots(self):
        assert sanitize_name("  Raft   Consensus... ") == "Raft Consensus"

    def test_falls_back_when_nothing_survives(self):
        assert sanitize_name('\\/:*?"<>|') == "Untitled"


class TestParseSubtopics:
    def test_parses_multiple_blocks(self):
        text = (
            "TITLE: Vector Clocks\n"
            "FOCUS: Ordering events without a global clock.\n"
            "QUESTIONS:\n"
            "- How do vector clocks differ from Lamport clocks?\n"
            "- When do they detect concurrency?\n"
            "TITLE: Gossip Protocols\n"
            "FOCUS: Epidemic dissemination of state.\n"
            "QUESTIONS:\n"
            "1. What convergence guarantees exist?\n"
        )
        subtopics = parse_subtopics(text)
        assert [s["title"] for s in subtopics] == ["Vector Clocks", "Gossip Protocols"]
        assert subtopics[0]["focus"] == "Ordering events without a global clock."
        assert subtopics[0]["questions"] == [
            "How do vector clocks differ from Lamport clocks?",
            "When do they detect concurrency?",
        ]
        assert subtopics[1]["questions"] == ["What convergence guarantees exist?"]

    def test_strips_stray_markup_characters(self):
        text = "TITLE: <Vector Clocks>\nFOCUS: </Ordering.>\nQUESTIONS:\n- <Why?>\n"
        subtopics = parse_subtopics(text)
        assert subtopics[0]["title"] == "Vector Clocks"
        assert subtopics[0]["focus"] == "Ordering."

    def test_returns_empty_on_unparseable_text(self):
        assert parse_subtopics("I could not produce subtopics, sorry.") == []


class TestComposeNote:
    def test_contains_frontmatter_questions_and_links(self):
        note = compose_note(
            "Distributed Systems",
            {"title": "Vector Clocks", "focus": "Ordering.", "questions": ["Why?"]},
            [{"title": "A Primer", "url": "https://example.com/vc"}],
        )
        assert note.startswith("---\nsource: research-assistant\nstatus: unread\n")
        assert "topic: Distributed Systems" in note
        assert "# Vector Clocks" in note
        assert "- [ ] Why?" in note
        assert "- [A Primer](https://example.com/vc)" in note
        assert "## My notes" in note


class TestBuildScaffoldFiles:
    def test_builds_one_note_per_subtopic_plus_index(self):
        subtopics = [
            {"title": "Vector Clocks", "focus": "f1", "questions": []},
            {"title": "Gossip", "focus": "f2", "questions": []},
        ]
        files = build_scaffold_files("Research", "Distributed Systems", subtopics, [[], []])
        assert set(files) == {
            "Research/Distributed Systems/Vector Clocks.md",
            "Research/Distributed Systems/Gossip.md",
            "Research/Distributed Systems/Distributed Systems.md",
        }

    def test_index_links_every_note(self):
        subtopics = [{"title": "Gossip", "focus": "", "questions": []}]
        files = build_scaffold_files("Research", "Topic", subtopics, [[]])
        assert "- [[Gossip]]" in files["Research/Topic/Topic.md"]

    def test_deduplicates_colliding_note_names(self):
        subtopics = [
            {"title": "Topic", "focus": "", "questions": []},  # collides with index
            {"title": "Gossip", "focus": "", "questions": []},
            {"title": "Gossip?", "focus": "", "questions": []},  # sanitizes to Gossip
        ]
        files = build_scaffold_files("Research", "Topic", subtopics, [[], [], []])
        assert set(files) == {
            "Research/Topic/Topic 2.md",
            "Research/Topic/Gossip.md",
            "Research/Topic/Gossip 2.md",
            "Research/Topic/Topic.md",
        }
        index = files["Research/Topic/Topic.md"]
        assert "- [[Topic 2]]" in index
        assert "- [[Gossip 2]]" in index


class TestComposeIndex:
    def test_lists_notes_in_order(self):
        index = compose_index("Topic", ["A", "B"])
        assert index.index("[[A]]") < index.index("[[B]]")
