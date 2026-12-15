"""The test suite must not depend on the developer's own settings."""

import json
import os
import subprocess
import sys
from pathlib import Path

from backend.app import config

ROOT = Path(__file__).resolve().parents[1]

# Every setting the app reads. Written out here rather than taken from
# tests/pinned_settings.py, so that dropping a pin there is caught.
DATA_PATHS = {
    "DATABASE_PATH": "jobtrack.db",
    "UPLOAD_DIR": "uploads",
    "SETTINGS_PATH": "settings.json",
}
EMPTY_SETTINGS = [
    "JOBTRACK_ALLOWED_HOSTS",
    "ANTHROPIC_MODEL",
    "JOBTRACK_AI_RATE_LIMIT",
    "JOBTRACK_AI_RATE_WINDOW_SECONDS",
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_AUTH_TOKEN",
]

# Imports tests/conftest.py the way pytest does (as tests.conftest, with the
# project root on sys.path), then reports what the app read and what is left
# in the environment. The Anthropic SDK is stubbed out because it takes most
# of the import time and reads none of these settings.
READ_SETTINGS = """
import json, os, sys, types

class _Stub(types.ModuleType):
    def __getattr__(self, name):
        return type(name, (Exception,), {})

sys.modules["anthropic"] = _Stub("anthropic")

import tests.conftest
from backend.app import config

pinning = sys.modules.get("tests.pinned_settings")
print(json.dumps({
    "sandbox": str(pinning._SANDBOX) if pinning else None,
    "environ": {name: os.environ.get(name) for name in json.loads(sys.argv[1])},
    "config": {
        "DATABASE_PATH": str(config.DATABASE_PATH),
        "UPLOAD_DIR": str(config.UPLOAD_DIR),
        "SETTINGS_PATH": str(config.SETTINGS_PATH),
        "model": config.ANTHROPIC_MODEL,
        "hosts": config.ALLOWED_HOSTS,
        "limit": [config.AI_RATE_LIMIT_REQUESTS, config.AI_RATE_LIMIT_WINDOW_SECONDS],
    },
}))
"""


def test_the_tests_run_with_the_pinned_settings():
    for name in EMPTY_SETTINGS:
        assert os.environ.get(name) == "", name
    for name, file_name in DATA_PATHS.items():
        assert Path(os.environ[name]).name == file_name, name
    assert config.ANTHROPIC_MODEL == "claude-opus-5-5"


def test_odd_settings_in_the_shell_do_not_reach_the_app(tmp_path):
    """
    An odd value for every setting, set in the shell, then conftest loaded as pytest loads it.

    Without the pinning, the app would read each of them: data in the shell's
    folders, an unsupported model, a limit of 1, a host that refuses the test
    client, and a key.
    """
    shell = {name: str(tmp_path / "shell" / file_name) for name, file_name in DATA_PATHS.items()}
    shell |= {
        "JOBTRACK_ALLOWED_HOSTS": "example.com",
        "ANTHROPIC_MODEL": "foo",
        "JOBTRACK_AI_RATE_LIMIT": "1",
        "JOBTRACK_AI_RATE_WINDOW_SECONDS": "3600",
        "ANTHROPIC_API_KEY": "sk-ant-from-the-developer-shell",
        "ANTHROPIC_AUTH_TOKEN": "token-from-the-developer-shell",
    }
    names = [*DATA_PATHS, *EMPTY_SETTINGS]
    assert sorted(shell) == sorted(names)

    result = subprocess.run(
        [sys.executable, "-c", READ_SETTINGS, json.dumps(names)],
        capture_output=True,
        text=True,
        cwd=ROOT,
        env={**os.environ, **shell},
        check=True,
    )
    seen = json.loads(result.stdout)

    assert seen["sandbox"] is not None, "conftest.py did not import tests.pinned_settings"
    sandbox = Path(seen["sandbox"])
    data_paths = {name: str(sandbox / file_name) for name, file_name in DATA_PATHS.items()}
    assert seen["environ"] == data_paths | dict.fromkeys(EMPTY_SETTINGS, "")
    assert seen["config"] == data_paths | {
        "model": "claude-opus-5-5",
        "hosts": [],
        "limit": [20, 60],
    }
