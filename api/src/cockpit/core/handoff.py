import re

from pydantic import BaseModel

# Every final reply ends with "**Pronto?** Sim/Não ..." and "**Você precisa:** ...", so the board can show
# the verdict without opening the conversation.
_READY = re.compile(r"^[^\w\n]*pronto\?[^\w\n]*(.*)$", re.IGNORECASE | re.MULTILINE)
_TODO = re.compile(r"^[^\w\n]*você precisa:[^\w\n]*(.*)$", re.IGNORECASE | re.MULTILINE)
_ITEM = re.compile(r"^\s*(?:\d+[.)]|[-*•])\s+(.+)$")
_MARKS = re.compile(r"\*\*|`")
_ANSWER = re.compile(r"^(?:sim|não|nao)\b[\s,.:;!-]*", re.IGNORECASE)


class Handoff(BaseModel):
    ready: bool | None
    # What the verdict adds after its "Sim"/"Não": what is missing, or what is done.
    note: str
    todo: list[str]


def read_handoff(text: str) -> Handoff | None:
    verdicts = list(_READY.finditer(text))
    if not verdicts:
        return None
    verdict = verdicts[-1]
    answer = _plain(verdict.group(1))
    return Handoff(ready=_ready(answer), note=_note(answer), todo=_todo(text[verdict.end() :]))


def _ready(answer: str) -> bool | None:
    word = answer.lower()
    if word.startswith("sim"):
        return True
    if word.startswith(("não", "nao")):
        return False
    return None


def _note(answer: str) -> str:
    return _ANSWER.sub("", answer).strip()


def _todo(rest: str) -> list[str]:
    match = _TODO.search(rest)
    if match is None:
        return []
    first = _plain(match.group(1))
    items = [first] if first else []
    for line in rest[match.end() :].splitlines()[1:]:
        item = _ITEM.match(line)
        if item is None:
            break
        items.append(_plain(item.group(1)))
    return [] if items and items[0].lower().startswith("nada") else items


def _plain(text: str) -> str:
    return _MARKS.sub("", text).strip()
