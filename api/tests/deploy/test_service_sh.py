import os
import subprocess
from pathlib import Path

import pytest

# Searched upward: mutmut runs the tests from a copy under api/mutants/.
SERVICE_SH = next(
    folder / "scripts" / "service.sh"
    for folder in Path(__file__).resolve().parents
    if (folder / "scripts" / "service.sh").is_file()
)


class Shell:
    """Runs a service.sh function with fake service managers that only log their arguments."""

    def __init__(self, tmp_path: Path, system: str) -> None:
        self.log = tmp_path / "calls.log"
        self.home = tmp_path / "home"
        self.home.mkdir()
        fakes = tmp_path / "bin"
        fakes.mkdir()
        for name in ("systemctl", "flock", "launchctl"):
            fake = fakes / name
            fake.write_text(f'#!/bin/sh\necho "$(basename "$0") $*" >> {self.log}\n')
            fake.chmod(0o755)
        self.env = {
            "PATH": f"{fakes}:{os.environ['PATH']}",
            "HOME": str(self.home),
            "COCKPIT_OS": system,
        }

    def run(self, script: str, **env: str) -> str:
        result = subprocess.run(  # noqa: S603
            ["/bin/bash", "-c", f'set -euo pipefail; source "{SERVICE_SH}"; {script}'],
            capture_output=True,
            text=True,
            check=True,
            env={**self.env, **env},
            cwd=self.home,
        )
        return result.stdout

    def calls(self) -> list[str]:
        return self.log.read_text().splitlines() if self.log.exists() else []


class TestServiceShOnLinux:
    @pytest.fixture
    def sut(self, tmp_path: Path) -> Shell:
        return Shell(tmp_path, "Linux")

    @pytest.mark.parametrize(
        ("script", "expected"),
        [
            ("svc_enable_host", "systemctl --user enable -q cockpit-host"),
            ("svc_active host", "systemctl --user is-active -q cockpit-host"),
            ("svc_stop api", "systemctl --user stop cockpit-api"),
            ("svc_restart api web", "systemctl --user restart cockpit-api cockpit-web"),
            ("svc_restart host", "systemctl --user restart cockpit-host"),
            ("exec 9>lock; lock_wait 120", "flock -w 120 9"),
            ("exec 9>lock; lock_try", "flock -n 9"),
        ],
    )
    def test_should_run_the_same_commands_as_before(
        self, sut: Shell, script: str, expected: str
    ) -> None:
        sut.run(script)

        assert sut.calls() == [expected]

    def test_should_put_the_host_socket_in_the_runtime_dir(self, sut: Shell) -> None:
        assert sut.run("host_socket", XDG_RUNTIME_DIR="/r") == "/r/cockpit-host.sock\n"

    def test_should_install_units_with_this_machine_paths(self, sut: Shell, tmp_path: Path) -> None:
        release = tmp_path / "release"
        (release / "deploy").mkdir(parents=True)
        (release / "deploy" / "cockpit-api.service").write_text("@ROOT@ @LIVE@ @PATH@\n")
        (release / "deploy" / "cockpit-watchdog.timer").write_text("[Timer]\n")

        sut.run("repo=/repo live=/live PATH=/p:$PATH; svc_install " + str(release))

        unit = sut.home / ".config" / "systemd" / "user" / "cockpit-api.service"
        assert unit.read_text().startswith("/repo /live /p:")
        assert sut.calls() == ["systemctl --user daemon-reload"]


class TestServiceShOnMacos:
    @pytest.fixture
    def sut(self, tmp_path: Path) -> Shell:
        return Shell(tmp_path, "Darwin")

    def test_should_reload_the_agent_to_restart(self, sut: Shell) -> None:
        sut.run("svc_restart api")

        uid = os.getuid()
        assert sut.calls() == [
            f"launchctl bootout gui/{uid}/com.eduviictor.cockpit-api",
            f"launchctl bootstrap gui/{uid} {sut.home}/Library/LaunchAgents/com.eduviictor.cockpit-api.plist",
        ]

    def test_should_put_the_host_socket_in_the_data_dir(self, sut: Shell) -> None:
        assert sut.run("host_socket") == f"{sut.home}/.local/share/cockpit/host.sock\n"

    def test_should_install_agents_with_this_machine_paths(
        self, sut: Shell, tmp_path: Path
    ) -> None:
        release = tmp_path / "release"
        (release / "deploy" / "launchd").mkdir(parents=True)
        (release / "deploy" / "launchd" / "com.eduviictor.cockpit-api.plist").write_text(
            "@ROOT@ @LIVE@ @HOME@ @DEFAULT_ACCOUNT@\n"
        )

        sut.run("repo=/repo live=/live; svc_install " + str(release))

        agent = sut.home / "Library" / "LaunchAgents" / "com.eduviictor.cockpit-api.plist"
        assert agent.read_text() == f"/repo /live {sut.home} personal\n"
        assert sut.calls() == []

    def test_should_take_the_default_account_from_the_environment(
        self, sut: Shell, tmp_path: Path
    ) -> None:
        agent = self.install_account_template(sut, tmp_path)

        sut.run(
            f"repo=/r live=/l; svc_install {tmp_path / 'release'}", COCKPIT_DEFAULT_ACCOUNT="work"
        )

        assert agent.read_text() == "work\n"

    def test_should_keep_the_default_account_of_the_installed_agent(
        self, sut: Shell, tmp_path: Path
    ) -> None:
        agent = self.install_account_template(sut, tmp_path)
        plutil = tmp_path / "bin" / "plutil"
        expected = f"-extract EnvironmentVariables.COCKPIT_DEFAULT_ACCOUNT raw {agent}"
        plutil.write_text(f'#!/bin/sh\n[ "$*" = "{expected}" ] && echo work\n')
        plutil.chmod(0o755)

        sut.run(f"repo=/r live=/l; svc_install {tmp_path / 'release'}")

        assert agent.read_text() == "work\n"

    def test_should_refuse_an_unknown_default_account_before_writing(
        self, sut: Shell, tmp_path: Path
    ) -> None:
        agent = self.install_account_template(sut, tmp_path)

        # An old release's service.sh left the placeholder itself in the installed agent once.
        with pytest.raises(subprocess.CalledProcessError, match="exit status 1"):
            sut.run(
                f"repo=/r live=/l; svc_install {tmp_path / 'release'}",
                COCKPIT_DEFAULT_ACCOUNT="@DEFAULT_ACCOUNT@",
            )

        assert not agent.exists()

    @staticmethod
    def install_account_template(sut: Shell, tmp_path: Path) -> Path:
        launchd = tmp_path / "release" / "deploy" / "launchd"
        launchd.mkdir(parents=True)
        (launchd / "com.eduviictor.cockpit-api.plist").write_text("@DEFAULT_ACCOUNT@\n")
        return sut.home / "Library" / "LaunchAgents" / "com.eduviictor.cockpit-api.plist"

    def test_should_hold_the_lock_after_taking_it(self, sut: Shell, tmp_path: Path) -> None:
        lock = tmp_path / "lock"
        # The second taker runs while the first shell still holds fd 9.
        out = sut.run(
            f"exec 9>{lock}; lock_try; (exec 9>{lock}; lock_try && echo taken || echo busy)"
        )

        assert out == "busy\n"


class TestSwapLink:
    @pytest.mark.parametrize("system", ["Linux", "Darwin"])
    def test_should_point_the_link_at_the_new_release(self, tmp_path: Path, system: str) -> None:
        if system != os.uname().sysname:
            pytest.skip("mv flags exist only on their own system")
        old, new = tmp_path / "old", tmp_path / "new"
        old.mkdir()
        new.mkdir()
        (tmp_path / "current").symlink_to(old)

        Shell(tmp_path, system).run(f"swap_link {new} {tmp_path / 'current'}")

        assert (tmp_path / "current").readlink() == new
        assert not (tmp_path / "current.tmp").exists()
