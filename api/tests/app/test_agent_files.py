import json
import logging
import stat
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from pydantic import ValidationError

from cockpit.app.agent_files import (
    RULES_LIMIT,
    Descriptor,
    build_agent,
    load_descriptor,
    midnight,
)
from cockpit.app.get_agent import GetAgent
from cockpit.app.save_agent_rules import SaveAgentRules
from cockpit.core.errors import AgentNotFoundError

NOW = datetime(2026, 12, 10, 12, tzinfo=UTC)
STATE_LIMIT = 10 * 1024 * 1024


class Folder:
    def __init__(self, root: Path) -> None:
        self.descriptors = root / "descriptors"
        self.state = root / "state.json"
        self.rules = root / "a" / "b" / "rules.md"
        self.descriptors.mkdir()

    def declare(self, **fields: object) -> None:
        body = {"name": "Edith", "state": str(self.state), "rules": str(self.rules), **fields}
        (self.descriptors / "edith.json").write_text(json.dumps(body))


@pytest.fixture
def folder(tmp_path: Path) -> Folder:
    found = Folder(tmp_path)
    found.declare()
    return found


class TestDescriptorPath:
    def test_should_explain_a_relative_path(self) -> None:
        with pytest.raises(ValidationError) as error:
            Descriptor(name="a", state="relative/state.json")

        assert "path must be absolute or start with ~" in str(error.value)

    @pytest.mark.parametrize("bad", ["~nouser_x/a", "/tmp/with\x00nul"])  # noqa: S108
    def test_should_explain_an_invalid_path(self, bad: str) -> None:
        with pytest.raises(ValidationError) as error:
            Descriptor(name="a", state=bad)

        assert "invalid path" in str(error.value)
        assert "must be absolute" not in str(error.value)


class TestLoadDescriptor:
    def test_should_log_which_descriptor_is_invalid(
        self, folder: Folder, caplog: pytest.LogCaptureFixture
    ) -> None:
        (folder.descriptors / "edith.json").write_text("{}")
        caplog.set_level(logging.WARNING)

        with pytest.raises(AgentNotFoundError):
            load_descriptor(folder.descriptors, "edith")

        assert "agent descriptor edith ignored: invalid" in caplog.text


class TestBuildAgent:
    def _state(self, folder: Folder, **fields: object) -> None:
        folder.state.write_text(json.dumps(fields))

    def test_should_report_the_last_run(self, folder: Folder) -> None:
        self._state(folder, last_run=NOW.isoformat())

        assert build_agent(folder.descriptors, "edith", NOW).last_run == NOW

    def test_should_be_ok_exactly_at_twice_the_interval(self, folder: Folder) -> None:
        folder.declare(interval_minutes=10)
        self._state(folder, last_run=(NOW - timedelta(minutes=20)).isoformat())

        assert build_agent(folder.descriptors, "edith", NOW).status == "ok"

    def test_should_list_only_today_by_default(self, folder: Folder) -> None:
        yesterday = midnight(NOW) - timedelta(hours=1)
        item = {"sent_at": yesterday.isoformat(), "alerted_at": yesterday.isoformat()}
        self._state(folder, items={"k": item})

        assert build_agent(folder.descriptors, "edith", NOW).alerts == []

    def test_should_count_as_seen_an_item_seen_at_midnight_sharp(self, folder: Folder) -> None:
        seen = midnight(NOW).isoformat()
        self._state(folder, items={"k": {"sent_at": seen, "seen_at": seen}})

        assert build_agent(folder.descriptors, "edith", NOW).seen_today == 1

    def test_should_read_a_state_of_exactly_10_mb(self, folder: Folder) -> None:
        head, tail = f'{{"last_run":"{NOW.isoformat()}","pad":"', '"}'
        pad = "x" * (STATE_LIMIT - len(head) - len(tail))
        folder.state.write_text(head + pad + tail)
        assert folder.state.stat().st_size == STATE_LIMIT

        assert build_agent(folder.descriptors, "edith", NOW).last_run == NOW

    def test_should_log_a_state_one_byte_above_10_mb(
        self, folder: Folder, caplog: pytest.LogCaptureFixture
    ) -> None:
        head, tail = f'{{"last_run":"{NOW.isoformat()}","pad":"', '"}'
        pad = "x" * (STATE_LIMIT + 1 - len(head) - len(tail))
        folder.state.write_text(head + pad + tail)
        caplog.set_level(logging.WARNING)

        detail = build_agent(folder.descriptors, "edith", NOW)

        assert (detail.last_run, detail.status) == (None, "failing")
        assert f"agent state {folder.state} unreadable: not a regular file or too large" in (
            caplog.text
        )

    def test_should_log_a_state_that_is_a_directory_as_not_regular(
        self, folder: Folder, caplog: pytest.LogCaptureFixture
    ) -> None:
        folder.state.mkdir()
        caplog.set_level(logging.WARNING)

        build_agent(folder.descriptors, "edith", NOW)

        assert "not a regular file or too large" in caplog.text


class TestGetAgent:
    @pytest.fixture
    def sut(self, folder: Folder) -> GetAgent:
        return GetAgent(folder.descriptors, lambda: NOW)

    def test_should_read_rules_of_exactly_the_limit(self, sut: GetAgent, folder: Folder) -> None:
        folder.rules.parent.mkdir(parents=True)
        folder.rules.write_bytes(b"a" * RULES_LIMIT)

        detail = sut("edith", 1)

        assert (len(detail.rules or ""), detail.rules_unreadable) == (RULES_LIMIT, False)

    def test_should_log_the_agent_and_why_the_rules_are_above_the_limit(
        self, sut: GetAgent, folder: Folder, caplog: pytest.LogCaptureFixture
    ) -> None:
        folder.rules.parent.mkdir(parents=True)
        folder.rules.write_bytes(b"a" * (RULES_LIMIT + 1))
        caplog.set_level(logging.WARNING)

        sut("edith", 1)

        assert "agent edith rules unreadable: larger than the rules limit" in caplog.text

    def test_should_log_the_agent_and_why_the_rules_are_not_a_file(
        self, sut: GetAgent, folder: Folder, caplog: pytest.LogCaptureFixture
    ) -> None:
        folder.rules.mkdir(parents=True)
        caplog.set_level(logging.WARNING)

        sut("edith", 1)

        assert "agent edith rules unreadable: not a regular file" in caplog.text


class TestSaveAgentRules:
    @pytest.fixture
    def sut(self, folder: Folder) -> SaveAgentRules:
        return SaveAgentRules(folder.descriptors)

    def test_should_create_every_missing_parent_folder(
        self, sut: SaveAgentRules, folder: Folder
    ) -> None:
        sut("edith", "hi")

        assert folder.rules.read_text() == "hi"

    def test_should_keep_the_mode_of_the_existing_file(
        self, sut: SaveAgentRules, folder: Folder
    ) -> None:
        folder.rules.parent.mkdir(parents=True)
        folder.rules.write_text("old")
        folder.rules.chmod(0o640)

        sut("edith", "new")

        assert stat.S_IMODE(folder.rules.stat().st_mode) == 0o640

    def test_should_write_the_target_of_a_symlinked_file(
        self, sut: SaveAgentRules, folder: Folder, tmp_path: Path
    ) -> None:
        target = tmp_path / "real.md"
        target.write_text("old")
        folder.rules.parent.mkdir(parents=True)
        folder.rules.symlink_to(target)

        sut("edith", "new")

        assert (folder.rules.is_symlink(), target.read_text()) == (True, "new")

    def test_should_accept_text_of_exactly_the_limit(
        self, sut: SaveAgentRules, folder: Folder
    ) -> None:
        sut("edith", "a" * RULES_LIMIT)

        assert folder.rules.stat().st_size == RULES_LIMIT

    def test_should_stage_a_tmp_file_beside_the_target_and_remove_it_on_failure(
        self, sut: SaveAgentRules, folder: Folder, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        staged: list[Path] = []

        def failing_replace(self: Path, target: Path) -> Path:
            staged.append(self)
            raise OSError("disk full")

        monkeypatch.setattr(Path, "replace", failing_replace)

        with pytest.raises(OSError, match="disk full"):
            sut("edith", "hi")

        [tmp] = staged
        assert (tmp.parent, tmp.suffix, tmp.exists()) == (folder.rules.parent, ".tmp", False)
        assert not folder.rules.exists()

    def test_should_raise_the_original_error_when_the_cleanup_also_fails(
        self, sut: SaveAgentRules, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def failing(self: Path, *args: object) -> Path:
            raise OSError("original")

        def failing_unlink(self: Path, missing_ok: bool = False) -> None:
            raise OSError("cleanup")

        monkeypatch.setattr(Path, "replace", failing)
        monkeypatch.setattr(Path, "unlink", failing_unlink)

        with pytest.raises(OSError, match="original"):
            sut("edith", "hi")
