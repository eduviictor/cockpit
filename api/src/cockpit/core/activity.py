from collections.abc import Mapping
from pathlib import PurePath

type Input = Mapping[str, object]

_FIXED = {
    "Glob": "Procurando arquivos",
    "Grep": "Buscando no código",
    "WebFetch": "Lendo uma página da web",
    "WebSearch": "Pesquisando na web",
    "TodoWrite": "Atualizando a lista de tarefas",
    "ExitPlanMode": "Plano pronto",
    "AskUserQuestion": "Fazendo uma pergunta",
}
_ON_FILE = {
    "Read": "Lendo",
    "Edit": "Editando",
    "MultiEdit": "Editando",
    "Write": "Escrevendo",
    "NotebookEdit": "Editando",
}


def describe(tool: str, tool_input: Input) -> str:
    """What the agent is doing, in words: the raw command stays in the detail."""
    if tool in _FIXED:
        return _FIXED[tool]
    if tool in _ON_FILE:
        return _on_file(_ON_FILE[tool], tool_input)
    return _with_input(tool, tool_input)


def _text(tool_input: Input, key: str) -> str:
    value = tool_input.get(key)
    return value.strip() if isinstance(value, str) else ""


def _on_file(verb: str, tool_input: Input) -> str:
    path = _text(tool_input, "file_path") or _text(tool_input, "notebook_path")
    return f"{verb} {PurePath(path).name}" if path else verb


def _with_input(tool: str, tool_input: Input) -> str:
    # Claude writes a short description with every command and subagent.
    description = _text(tool_input, "description")
    if tool == "Bash":
        return description or "Rodando um comando"
    if tool in ("Task", "Agent"):
        return f"Agente: {description}" if description else "Chamando um agente"
    if tool == "Skill":
        skill = _text(tool_input, "skill")
        return f"Usando a skill {skill}" if skill else "Usando uma skill"
    return _other(tool)


def _other(tool: str) -> str:
    if tool.startswith("mcp__"):
        return f"Usando {tool.split('__')[1]}"
    return f"Usando {tool}" if tool else "Usando uma ferramenta"
