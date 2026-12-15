"""The test suite must not depend on the developer's own settings."""

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_suite_ignores_settings_from_the_developer_environment(tmp_path):
    """
    Run the tests most sensitive to the AI settings with odd values set in the shell.

    Without the settings pinned in conftest.py, an unsupported model fails
    every AI test and a limit of 1 refuses the second AI request of a test.
    """
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "-p",
            "no:cacheprovider",
            "tests/test_ai.py",
            "tests/test_settings.py",
            "tests/test_rate_limit.py",
        ],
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
        check=False,
    )

    assert result.returncode == 0, result.stdout[-3000:]
