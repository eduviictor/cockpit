import pytest

from cockpit.core.handoff import Handoff, read_handoff

REPLY = """Mergeado: o PR #18 está na main.

**Pronto?** Não, falta o PD revisar os prints.

**Você precisa:**
1. Tocar em **Atualizar** no rodapé.
2. Abrir `http://localhost:3000`.
3. Escolher o próximo.

Depois disso sigo."""


class TestReadHandoff:
    def test_should_read_verdict_note_and_numbered_list(self) -> None:
        assert read_handoff(REPLY) == Handoff(
            ready=False,
            note="falta o PD revisar os prints.",
            todo=[
                "Tocar em Atualizar no rodapé.",
                "Abrir http://localhost:3000.",
                "Escolher o próximo.",
            ],
        )

    def test_should_read_a_single_line_ready_reply(self) -> None:
        text = (
            'Feito.\n\n**Pronto?** Sim, o PR #19 está pronto.\n\n**Você precisa:** dizer "mergeia".'
        )
        assert read_handoff(text) == Handoff(
            ready=True, note="o PR #19 está pronto.", todo=['dizer "mergeia".']
        )

    @pytest.mark.parametrize("todo", ["nada", "Nada, sigo sozinho.", "**nada**"])
    def test_should_treat_nothing_to_do_as_empty(self, todo: str) -> None:
        handoff = read_handoff(f"**Pronto?** Sim.\n**Você precisa:** {todo}")
        assert handoff == Handoff(ready=True, note="", todo=[])

    def test_should_keep_an_intro_line_before_the_list(self) -> None:
        text = "**Pronto?** Sim.\n**Você precisa:** duas coisas:\n- mergear\n- atualizar\n\n- outra lista"
        handoff = read_handoff(text)
        assert handoff is not None
        assert handoff.todo == ["duas coisas:", "mergear", "atualizar"]

    def test_should_use_the_last_verdict(self) -> None:
        text = "**Pronto?** Não.\n\nmais tarde\n\n**Pronto?** Sim.\n**Você precisa:** nada"
        assert read_handoff(text) == Handoff(ready=True, note="", todo=[])

    @pytest.mark.parametrize(
        ("answer", "ready"),
        [("Sim", True), ("sim!", True), ("Não", False), ("nao, falta X", False), ("Quase", None)],
    )
    def test_should_read_the_verdict_word(self, answer: str, ready: bool | None) -> None:
        handoff = read_handoff(f"**Pronto?** {answer}")
        assert handoff is not None
        assert handoff.ready is ready
        assert handoff.todo == []

    def test_should_ignore_a_todo_line_before_the_verdict(self) -> None:
        handoff = read_handoff("**Você precisa:** nada antes\n**Pronto?** Sim.")
        assert handoff == Handoff(ready=True, note="", todo=[])

    def test_should_return_none_without_a_verdict(self) -> None:
        assert read_handoff("Terminei o refactor.\n**Você precisa:** revisar") is None

    def test_should_not_take_pronto_inside_a_sentence(self) -> None:
        assert read_handoff("Está pronto? Acho que sim.") is None
