"""
Pins every setting the app reads, on import. Imported by conftest.py first.

The app reads its settings once, when backend.app.config is imported, from
the environment and from the project's .env file (which never overrides a
variable that is already set). Every setting is pinned here, before the app
is imported, so neither a developer's shell nor their .env can change what
the tests see: empty means the default, and the data paths point into a
throwaway folder in case a test forgets its own fixture.
"""

import atexit
import os
import shutil
import tempfile
from pathlib import Path

_SANDBOX = Path(tempfile.mkdtemp(prefix="jobtrack-tests-"))
atexit.register(shutil.rmtree, _SANDBOX, ignore_errors=True)

PINNED_SETTINGS = {
    "DATABASE_PATH": str(_SANDBOX / "jobtrack.db"),
    "UPLOAD_DIR": str(_SANDBOX / "uploads"),
    "SETTINGS_PATH": str(_SANDBOX / "settings.json"),
    "JOBTRACK_ALLOWED_HOSTS": "",
    "ANTHROPIC_MODEL": "",
    "JOBTRACK_AI_RATE_LIMIT": "",
    "JOBTRACK_AI_RATE_WINDOW_SECONDS": "",
    "ANTHROPIC_API_KEY": "",
    "ANTHROPIC_AUTH_TOKEN": "",
}
os.environ.update(PINNED_SETTINGS)
