"""The test suite must not depend on the developer's own settings."""

import json
import os
import subprocess
import sys
from pathlib import Path

from backend.app import config
from tests.pinned_settings import PINNED_SETTINGS

ROOT = Path(__file__).resolve().parents[1]

# Imports the pinning the way conftest.py does, then the app's settings, and
# prints what the app would see. Only config is imported, which is fast.
READ_SETTINGS = """
import json, os
import tests.pinned_settings
from backend.app import config
print(json.dumps({
    "model": config.ANTHROPIC_MODEL,
    "hosts": config.ALLOWED_HOSTS,
    "limit": [config.AI_RATE_LIMIT_REQUESTS, config.AI_RATE_LIMIT_WINDOW_SECONDS],
    "api_key": os.environ["ANTHROPIC_API_KEY"],
}))
"""


def test_the_tests_run_with_the_pinned_settings():
    assert {name: os.environ[name] for name in PINNED_SETTINGS} == PINNED_SETTINGS
    assert config.ANTHROPIC_MODEL == "claude-opus-5-5"


def test_odd_settings_in_the_shell_do_not_reach_the_app():
    """
    Odd values for the model, the limit, the allowed hosts and the key, set in the shell.

    Without the pinning, the app would read each of them: an unsupported
    model, a limit of 1, a host that refuses the test client, and a key.
    """
    result = subprocess.run(
        [sys.executable, "-c", READ_SETTINGS],
        capture_output=True,
        text=True,
        cwd=ROOT,
        env={
            **os.environ,
            "ANTHROPIC_MODEL": "foo",
            "JOBTRACK_AI_RATE_LIMIT": "1",
            "JOBTRACK_AI_RATE_WINDOW_SECONDS": "3600",
            "JOBTRACK_ALLOWED_HOSTS": "example.com",
            "ANTHROPIC_API_KEY": "sk-ant-from-the-developer-shell",
        },
        check=True,
    )

    assert json.loads(result.stdout) == {
        "model": "claude-opus-5-5",
        "hosts": [],
        "limit": [20, 60],
        "api_key": "",
    }
