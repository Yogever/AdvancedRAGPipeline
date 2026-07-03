from langgraph.graph import END

from research_assistant.graph import parse_continuation_choice


class TestParseContinuationChoice:
    def test_numeric_choices(self):
        assert parse_continuation_choice("1") == ("primer", "generate_primer")
        assert parse_continuation_choice("2") == ("reading_list", "find_reading")
        assert parse_continuation_choice("3") == ("scaffold", "create_scaffold")
        assert parse_continuation_choice("4") == ("done", END)

    def test_word_aliases(self):
        assert parse_continuation_choice("Primer") == ("primer", "generate_primer")
        assert parse_continuation_choice("  WEB ") == ("reading_list", "find_reading")
        assert parse_continuation_choice("obsidian") == ("scaffold", "create_scaffold")
        assert parse_continuation_choice("done") == ("done", END)

    def test_invalid_answers_return_none(self):
        assert parse_continuation_choice("") is None
        assert parse_continuation_choice("5") is None
        assert parse_continuation_choice("tell me more") is None
        assert parse_continuation_choice(None) is None
