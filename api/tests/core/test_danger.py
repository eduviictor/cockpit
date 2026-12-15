import pytest

from cockpit.core.danger import is_dangerous, read_questions, summarize
from cockpit.core.models import Question, QuestionOption


class TestIsDangerous:
    @pytest.mark.parametrize(
        "command",
        [
            "rm -rf build",
            "RM  -RF /",
            "git push --force origin main",
            "git push -f",
            "psql -c 'DROP TABLE users'",
            "git reset --hard HEAD~1",
        ],
    )
    def test_should_flag_destructive_bash(self, command: str) -> None:
        assert is_dangerous("Bash", {"command": command}) is True

    @pytest.mark.parametrize(
        "command", ["rm file.txt", "git push origin main", "git push -force-with", "ls"]
    )
    def test_should_pass_ordinary_bash(self, command: str) -> None:
        assert is_dangerous("Bash", {"command": command}) is False

    def test_should_ignore_other_tools(self) -> None:
        assert is_dangerous("Write", {"command": "rm -rf /"}) is False

    def test_should_ignore_missing_command(self) -> None:
        assert is_dangerous("Bash", {"command": 42}) is False


class TestSummarize:
    @pytest.mark.parametrize(
        ("tool_input", "expected"),
        [
            ({"file_path": "a.py"}, "Read a.py"),
            ({"path": "src"}, "Read src"),
            ({"url": "https://x.dev"}, "Read https://x.dev"),
            ({"pattern": "*.py"}, "Read *.py"),
            ({"command": "ls", "file_path": "a.py"}, "Read ls"),
            ({"file_path": "", "path": "src"}, "Read src"),
            ({"file_path": 3, "path": "src"}, "Read src"),
        ],
    )
    def test_should_prefix_tool_to_first_useful_field(
        self, tool_input: dict[str, object], expected: str
    ) -> None:
        assert summarize("Read", tool_input) == expected

    def test_should_show_bash_command_alone(self) -> None:
        assert summarize("Bash", {"command": "uv run pytest"}) == "uv run pytest"

    def test_should_show_the_plan_to_approve(self) -> None:
        assert summarize("ExitPlanMode", {"plan": "1. a\n2. b"}) == "1. a\n2. b"

    @pytest.mark.parametrize("plan", ["", 3, None])
    def test_should_name_the_tool_when_the_plan_is_missing(self, plan: object) -> None:
        assert summarize("ExitPlanMode", {"plan": plan}) == "ExitPlanMode"

    def test_should_not_read_plan_key_of_other_tools(self) -> None:
        assert summarize("Write", {"plan": "x"}) == "Write"

    def test_should_fall_back_to_tool_name(self) -> None:
        assert summarize("mcp__x__y", {"other": "v"}) == "mcp__x__y"


ASK = {
    "questions": [
        {
            "question": "Qual banco?",
            "header": "Banco",
            "options": [{"label": "Postgres", "description": "Relacional"}, {"label": "SQLite"}],
            "multiSelect": True,
        },
        {"question": "Cache?", "options": [{"label": "Sim"}]},
    ]
}


class TestReadQuestions:
    def test_should_read_questions_and_options(self) -> None:
        assert read_questions(ASK) == [
            Question(
                question="Qual banco?",
                header="Banco",
                options=[
                    QuestionOption(label="Postgres", description="Relacional"),
                    QuestionOption(label="SQLite"),
                ],
                multi_select=True,
            ),
            Question(question="Cache?", options=[QuestionOption(label="Sim")]),
        ]

    @pytest.mark.parametrize("questions", [None, "x", [{"question": "sem opções"}]])
    def test_should_read_nothing_from_malformed_input(self, questions: object) -> None:
        assert read_questions({"questions": questions}) == []

    def test_should_summarize_with_the_first_question(self) -> None:
        assert summarize("AskUserQuestion", ASK) == "Qual banco?"

    def test_should_name_the_tool_without_questions(self) -> None:
        assert summarize("AskUserQuestion", {}) == "AskUserQuestion"
