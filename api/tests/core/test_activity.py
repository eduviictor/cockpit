import pytest

from cockpit.core.activity import describe


class TestDescribe:
    @pytest.mark.parametrize(
        ("tool", "tool_input", "expected"),
        [
            (
                "Bash",
                {"command": "git -C x log", "description": "Ver os últimos commits"},
                "Ver os últimos commits",
            ),
            ("Bash", {"command": "ls", "description": "  "}, "Rodando um comando"),
            ("Bash", {"command": "ls"}, "Rodando um comando"),
            ("Read", {"file_path": "/srv/app/src/main.py"}, "Lendo main.py"),
            ("Read", {}, "Lendo"),
            ("Edit", {"file_path": "/a/b.ts"}, "Editando b.ts"),
            ("MultiEdit", {"file_path": "/a/b.ts"}, "Editando b.ts"),
            ("Write", {"file_path": "/a/novo.md"}, "Escrevendo novo.md"),
            ("NotebookEdit", {"notebook_path": "/n/caderno.ipynb"}, "Editando caderno.ipynb"),
            ("Grep", {"pattern": "def x"}, "Buscando no código"),
            ("Glob", {"pattern": "**/*.py"}, "Procurando arquivos"),
            ("WebFetch", {"url": "https://x"}, "Lendo uma página da web"),
            ("WebSearch", {"query": "x"}, "Pesquisando na web"),
            ("TodoWrite", {"todos": []}, "Atualizando a lista de tarefas"),
            ("ExitPlanMode", {"plan": "1. a"}, "Plano pronto"),
            ("Task", {"description": "Revisar o diff"}, "Agente: Revisar o diff"),
            ("Agent", {}, "Chamando um agente"),
            ("Skill", {"skill": "fluxo"}, "Usando a skill fluxo"),
            ("Skill", {"skill": 3}, "Usando uma skill"),
            ("mcp__context-mode__ctx_execute", {}, "Usando context-mode"),
            ("Outra", {}, "Usando Outra"),
            ("", {}, "Usando uma ferramenta"),
        ],
    )
    def test_should_say_what_the_tool_does(
        self, tool: str, tool_input: dict[str, object], expected: str
    ) -> None:
        assert describe(tool, tool_input) == expected
