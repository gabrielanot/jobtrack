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

RANGE = "{} must be a whole number from 1 to 2147483647"

pytestmark = pytest.mark.skipif(shutil.which("sh") is None, reason="needs a POSIX sh")


def chowned(log):
    """{path: "uid:gid"} for every chown in the log."""
    owners = {}
    for line in log:
        if line.startswith("chown "):
            _, *args = line.split(" ")
            if args[0] == "-h":
                args = args[1:]
            owner, *paths = args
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
        ({"PUID": "0", "PGID": "0"}, "PUID must not be 0: the app never runs as root."),
        ({"PUID": "1000", "PGID": "0"}, "PGID must not be 0: the app never runs as root."),
        ({"PUID": "00", "PGID": "1000"}, RANGE.format("PUID")),
        ({"PUID": "-1", "PGID": "1000"}, RANGE.format("PUID")),
        ({"PUID": "1000", "PGID": "1e3"}, RANGE.format("PGID")),
        ({"PUID": "root", "PGID": "1000"}, RANGE.format("PUID")),
        ({"PUID": " 1000", "PGID": "1000"}, RANGE.format("PUID")),
        ({"PUID": "1000", "PGID": "1000.5"}, RANGE.format("PGID")),
        ({"PUID": "2147483648", "PGID": "1000"}, RANGE.format("PUID")),
        ({"PUID": "1000", "PGID": "4294967294"}, RANGE.format("PGID")),
        ({"PUID": "99999999999999999999", "PGID": "1000"}, RANGE.format("PUID")),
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


def test_the_highest_id_is_accepted(entrypoint):
    result, log = entrypoint(PUID="2147483647", PGID="2147483647")

    assert result.returncode == 0, result.stderr
    assert "--reuid=2147483647 --regid=2147483647" in log[-1]


@pytest.mark.parametrize("value", ["00", "abc", "2147483648"])
def test_only_0_is_called_root(entrypoint, value):
    result, _ = entrypoint(PUID=value, PGID="1000")

    assert "root" not in result.stderr


# ---------- Links and other odd entries left by the previous user ----------


def plant_links(tmp_path):
    """A symlink to a file outside, a broken symlink and a fifo, in each folder."""
    outside = tmp_path / "outside"
    outside.mkdir()
    target = outside / "entrypoint.sh"
    target.write_text("#!/bin/sh\n")
    planted = []
    for folder in (tmp_path / "data", tmp_path / "uploads"):
        folder.mkdir(exist_ok=True)
        (folder / "evil").symlink_to(target)
        (folder / "dangling").symlink_to(outside / "missing")
        os.mkfifo(folder / "pipe")
        planted += [folder / "evil", folder / "dangling", folder / "pipe"]
    return target, planted


def test_links_and_fifos_are_never_handed_over(entrypoint, tmp_path):
    _, planted = plant_links(tmp_path)

    result, log = entrypoint(PUID="1000", PGID="1001")

    assert result.returncode == 0, result.stderr
    owners = chowned(log)
    assert not {str(path) for path in planted} & set(owners)
    assert owners == data_entries(tmp_path, "1000:1001")
    # And chown itself is told never to follow a link.
    assert all(line.startswith("chown -h ") for line in log if line.startswith("chown"))


def test_a_symlink_in_place_of_the_database_is_not_followed(entrypoint, tmp_path):
    (tmp_path / "data").mkdir()
    would_be_created = tmp_path / "outside-file"
    (tmp_path / "data" / "jobtrack.db").symlink_to(would_be_created)

    result, log = entrypoint(PUID="1000", PGID="1001")

    assert result.returncode == 0, result.stderr
    assert not would_be_created.exists()
    assert str(tmp_path / "data" / "jobtrack.db") not in chowned(log)


@pytest.mark.skipif(os.getuid() != 0, reason="needs root to chown for real")
def test_a_switch_of_ids_leaves_link_targets_alone(entrypoint, tmp_path):
    """QA's case: links left by 10001, then a restart with PUID/PGID, with the real chown."""
    entrypoint()
    target, planted = plant_links(tmp_path)
    os.chown(target, 0, 0)
    for path in [*data_entries(tmp_path, ""), *planted]:
        os.chown(path, 10001, 10001, follow_symlinks=False)
    (tmp_path / "bin" / "chown").unlink()

    result, _ = entrypoint(PUID="1000", PGID="1001")

    assert (target.stat().st_uid, target.stat().st_gid) == (0, 0)
    assert result.returncode == 0, result.stderr
    for path in planted:
        assert os.lstat(path).st_uid == 10001, path
    for path in data_entries(tmp_path, ""):
        assert (os.stat(path).st_uid, os.stat(path).st_gid) == (1000, 1001), path
