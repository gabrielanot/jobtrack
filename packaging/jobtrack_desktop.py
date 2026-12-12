"""Entry point PyInstaller builds the desktop app from (see jobtrack.spec)."""

import sys

from backend.app.desktop import main

if __name__ == "__main__":
    sys.exit(main())
