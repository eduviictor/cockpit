import re
from collections.abc import Mapping

from pydantic import TypeAdapter, ValidationError

from cockpit.core.models import Question

PLAN_TOOL = "ExitPlanMode"
ASK_TOOL = "AskUserQuestion"
_DANGER = re.compile(r"rm\s+-rf|push\s+(--force|-f\b)|drop\s+table|reset\s+--hard", re.IGNORECASE)


def is_dangerous(tool: str, tool_input: Mapping[str, object]) -> bool:
    if tool != "Bash":
        return False
    command = tool_input.get("command")
    return isinstance(command, str) and _DANGER.search(command) is not None


def summarize(tool: str, tool_input: Mapping[str, object]) -> str:
    if tool == PLAN_TOOL:
        return _plan(tool_input) or tool
    if tool == ASK_TOOL:
        questions = read_questions(tool_input)
        return questions[0].question if questions else tool
    for key in ("command", "file_path", "path", "url", "pattern"):
        value = tool_input.get(key)
        if isinstance(value, str) and value:
            return value if tool == "Bash" else f"{tool} {value}"
    return tool


def _plan(tool_input: Mapping[str, object]) -> str:
    plan = tool_input.get("plan")
    return plan if isinstance(plan, str) else ""


_QUESTIONS = TypeAdapter(list[Question])


def read_questions(tool_input: Mapping[str, object]) -> list[Question]:
    try:
        return _QUESTIONS.validate_python(tool_input.get("questions"))
    except ValidationError:
        return []
