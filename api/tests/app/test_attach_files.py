import asyncio
from pathlib import Path

import pytest
from fakes import NOW, FakeAgent, InMemoryStore

from cockpit.app.registry import SessionRegistry
from cockpit.core.errors import AttachmentsUnavailableError
from cockpit.core.models import Account, EntryKind, Image, Session, SessionStatus, Upload
from cockpit.storage.attachments import FolderAttachments

PDF = Upload(name="nota.pdf", data=b"JVBERg==")
PNG = Image(media_type="image/png", data="aGk=")


def saved(status: SessionStatus = SessionStatus.PAUSED) -> Session:
    return Session(
        id="a",
        title="a",
        cwd="/srv/project",
        account=Account.PERSONAL,
        status=status,
        claude_session_id="c1",
        created_at=NOW,
        updated_at=NOW,
    )


@pytest.fixture
def agent() -> FakeAgent:
    return FakeAgent()


@pytest.fixture
def store(tmp_path: Path) -> FolderAttachments:
    return FolderAttachments(tmp_path / "anexos")


@pytest.fixture
def sut(agent: FakeAgent, store: FolderAttachments) -> SessionRegistry:
    return SessionRegistry(agent, InMemoryStore([saved()]), lambda: NOW, attachments=store)


class TestAttachFiles:
    def test_should_save_the_file_and_tell_claude_where(
        self, sut: SessionRegistry, agent: FakeAgent, store: FolderAttachments
    ) -> None:
        async def scenario() -> None:
            await sut.resume("a")
            await sut.send("a", "lê", files=[PDF])

        asyncio.run(scenario())
        [file] = sut.conversation("a")[-1].files
        assert (file.name, Path(file.path).read_bytes()) == ("nota.pdf", b"%PDF")
        assert Path(file.path).is_relative_to(store.root / "a")
        assert agent.handles[0].sent == [f"lê\n<attached-file>{file.path}</attached-file>"]

    def test_should_name_the_files_of_a_queued_message(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        async def scenario() -> list[str]:
            await sut.resume("a")
            await sut.send("a", "primeira")
            await sut.send("a", "veja", [PNG], files=[PDF])
            return [m.text for m in sut.get("a").queue]

        assert asyncio.run(scenario()) == ["veja\n(1 imagem anexada, nota.pdf)"]

    def test_should_name_files_sent_alone_in_the_queue(self, sut: SessionRegistry) -> None:
        async def scenario() -> list[str]:
            await sut.resume("a")
            await sut.send("a", "primeira")
            await sut.send("a", "", files=[PDF, PDF])
            return [m.text for m in sut.get("a").queue]

        assert asyncio.run(scenario()) == ["(nota.pdf, nota.pdf)"]

    def test_should_start_a_session_with_images_and_files(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        asyncio.run(sut.start(saved(SessionStatus.RUNNING), "resume", [PNG], [PDF]))
        [said] = sut.conversation("a")
        assert (said.kind, said.text, said.images, [f.name for f in said.files]) == (
            EntryKind.USER,
            "resume",
            [PNG],
            ["nota.pdf"],
        )
        assert agent.handles[0].sent == [
            f"resume\n<attached-file>{said.files[0].path}</attached-file>"
        ]
        assert agent.handles[0].images == [[PNG]]

    def test_should_refuse_files_without_a_place_to_keep_them(self, agent: FakeAgent) -> None:
        sut = SessionRegistry(agent, InMemoryStore([saved()]), lambda: NOW)

        async def scenario() -> None:
            await sut.resume("a")
            await sut.send("a", "lê", files=[PDF])

        with pytest.raises(AttachmentsUnavailableError):
            asyncio.run(scenario())
        assert agent.handles[0].sent == []

    def test_should_send_plain_text_as_it_was(self, sut: SessionRegistry, agent: FakeAgent) -> None:
        async def scenario() -> None:
            await sut.resume("a")
            await sut.send("a", "oi")

        asyncio.run(scenario())
        assert (agent.handles[0].sent, sut.conversation("a")[-1].files) == (["oi"], [])
