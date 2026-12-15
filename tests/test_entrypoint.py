"""
docker-entrypoint.sh, run under sh with stand-ins for the commands that need
root (id, chown, setpriv), so its checks and choices are tested without Docker.
"""

import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

ENTRYPOINT = Path(__file__).resolve().parents[1] / "docker-entrypoint.sh"

STUBS = {
    # The uid the container was started as.
    "id": 'echo "$STUB_UID"',
    "chown": 'echo "chown $*" >> "$STUB_LOG"',
    # Records how root would be dropped instead of dropping it.
    "setpriv": 'echo "setpriv $* HOME=$HOME" >> "$STUB_LOG"',
}

pytestmark = pytest.mark.skipif(shutil.which("sh") is None, reason="needs a POSIX sh")


def chowned(log):
    """{path: "uid:gid"} for every chown in the log."""
    owners = {}
    for line in log:
        if line.startswith("chown "):
            _, owner, *paths = line.split(" ")
            owners |= dict.fromkeys(paths, owner)
    return owners


def data_entries(tmp_path, owner):
    """The folders and the database file, all owned by `owner`."""
    paths = [tmp_path / "data", tmp_path / "data" / "jobtrack.db", tmp_path / "uploads"]
    return {str(path): owner for path in paths}


@pytest.fixture
def entrypoint(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, body in STUBS.items():
        stub = bin_dir / name
        stub.write_text(f"#!/bin/sh\n{body}\n")
        stub.chmod(stub.stat().st_mode | stat.S_IXUSR)
    log = tmp_path / "log"
    log.touch()

    def run(started_as="0", **settings):
        env = {
            "PATH": f"{bin_dir}{os.pathsep}/usr/bin{os.pathsep}/bin",
            "STUB_UID": started_as,
            "STUB_LOG": str(log),
            "DATABASE_PATH": str(tmp_path / "data" / "jobtrack.db"),
            "UPLOAD_DIR": str(tmp_path / "uploads"),
            **settings,
        }
        result = subprocess.run(
            ["sh", str(ENTRYPOINT), "sh", "-c", 'echo "app ran as is, HOME=$HOME" >> "$STUB_LOG"'],
            env=env,
            capture_output=True,
            text=True,
        )
        return result, log.read_text().splitlines()

    return run


def test_without_puid_and_pgid_the_app_runs_as_jobtrack(entrypoint, tmp_path):
    result, log = entrypoint()

    assert result.returncode == 0, result.stderr
    assert chowned(log) == data_entries(tmp_path, "10001:10001")
    assert log[-1] == (
        "setpriv --reuid=jobtrack --regid=jobtrack --init-groups --no-new-privs "
        '-- sh -c echo "app ran as is, HOME=$HOME" >> "$STUB_LOG" HOME=/home/jobtrack'
    )


def test_empty_puid_and_pgid_mean_unset(entrypoint):
    result, log = entrypoint(PUID="", PGID="")

    assert result.returncode == 0, result.stderr
    assert "--reuid=jobtrack --regid=jobtrack --init-groups --no-new-privs" in log[-1]


def test_puid_and_pgid_choose_the_owner_and_the_user(entrypoint, tmp_path):
    result, log = entrypoint(PUID="1000", PGID="1001")

    assert result.returncode == 0, result.stderr
    assert chowned(log) == data_entries(tmp_path, "1000:1001")
    assert log[-1].startswith("setpriv --reuid=1000 --regid=1001 --clear-groups --no-new-privs -- ")
    assert log[-1].endswith(" HOME=/tmp")


@pytest.mark.parametrize(
    ("settings", "message"),
    [
        ({"PUID": "0", "PGID": "0"}, "PUID must be a positive whole number"),
        ({"PUID": "1000", "PGID": "0"}, "PGID must be a positive whole number"),
        ({"PUID": "00", "PGID": "1000"}, "PUID must be a positive whole number"),
        ({"PUID": "-1", "PGID": "1000"}, "PUID must be a positive whole number"),
        ({"PUID": "1000", "PGID": "1e3"}, "PGID must be a positive whole number"),
        ({"PUID": "root", "PGID": "1000"}, "PUID must be a positive whole number"),
        ({"PUID": " 1000", "PGID": "1000"}, "PUID must be a positive whole number"),
        ({"PUID": "1000", "PGID": "1000.5"}, "PGID must be a positive whole number"),
        ({"PUID": "4294967295", "PGID": "1000"}, "PUID is too large"),
        ({"PUID": "99999999999999999999", "PGID": "1000"}, "PUID is too large"),
        ({"PUID": "1000"}, "set both PUID and PGID, or neither"),
        ({"PGID": "1000"}, "set both PUID and PGID, or neither"),
    ],
)
def test_bad_puid_or_pgid_stops_the_container(entrypoint, settings, message):
    result, log = entrypoint(**settings)

    assert result.returncode == 1
    assert message in result.stderr
    assert log == []  # nothing re-owned, nothing run


def test_started_as_another_user_the_app_runs_as_is(entrypoint):
    result, log = entrypoint(started_as="1000")

    assert result.returncode == 0, result.stderr
    assert log == ["app ran as is, HOME="]


def test_started_as_another_user_puid_and_pgid_are_ignored_with_a_note(entrypoint):
    result, log = entrypoint(started_as="1000", PUID="1234", PGID="1234")

    assert result.returncode == 0, result.stderr
    assert "PUID/PGID are ignored" in result.stderr
    assert log == ["app ran as is, HOME="]


def second_run(log):
    """The log lines after the first run's setpriv."""
    first_end = next(i for i, line in enumerate(log) if line.startswith("setpriv"))
    return log[first_end + 1 :]


def test_entries_already_owned_by_the_target_ids_are_left_alone(entrypoint, tmp_path):
    entrypoint()  # creates the folders and the database file, owned by whoever runs pytest
    uid, gid = os.getuid() or 4242, os.getgid() or 4242
    if os.getuid() == 0:
        for path in data_entries(tmp_path, ""):
            os.chown(path, uid, gid)

    result, log = entrypoint(PUID=str(uid), PGID=str(gid))

    assert result.returncode == 0, result.stderr
    assert chowned(second_run(log)) == {}


@pytest.mark.skipif(os.getuid() != 0, reason="needs root to give a file to uid 10001")
def test_data_owned_by_10001_is_handed_to_the_new_ids(entrypoint, tmp_path):
    entrypoint()
    resume = tmp_path / "uploads" / "resume.pdf"
    resume.touch()
    for path in [*data_entries(tmp_path, ""), resume]:
        os.chown(path, 10001, 10001)

    result, log = entrypoint(PUID="1000", PGID="1000")

    assert result.returncode == 0, result.stderr
    assert chowned(second_run(log)) == data_entries(tmp_path, "1000:1000") | {
        str(resume): "1000:1000"
    }
