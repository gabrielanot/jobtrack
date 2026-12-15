# Contributing to JobTrack

Thank you for your interest in contributing! This is a learning project, and contributions are welcome.

## Getting Started

1. Fork the repository
2. Create a new branch (`git checkout -b feature/your-feature`)
3. Make your changes
4. Run tests and linting (`pytest tests/`, `ruff check backend/ tests/`, `ruff format --check backend/ tests/`)
5. Commit your changes (`git commit -m 'Add some feature'`)
6. Push to the branch (`git push origin feature/your-feature`)
7. Open a Pull Request

## Code Style

- Follow PEP 8 for Python code
- Use meaningful variable names
- Add docstrings to functions
- Write tests for new features

## Running Tests

The test and lint tools are not in `requirements.txt`, which holds only what the app needs to run (and is all the launchers, the Docker image and the desktop app install):

```bash
pip install -r requirements-dev.txt
pytest tests/ -v
ruff check backend/ tests/
ruff format --check backend/ tests/
```

CI runs the same three commands on every pull request.

## Building the Desktop App

The desktop app (`backend/app/desktop.py`) is packaged with PyInstaller:

```bash
pip install -r requirements.txt -r packaging/requirements.txt
pyinstaller --noconfirm --clean packaging/jobtrack.spec
dist/JobTrack --self-test        # Windows: dist\JobTrack.exe; macOS: dist/JobTrack.app/Contents/MacOS/JobTrack
```

PyInstaller builds for the system it runs on. The `Desktop app` workflow builds the Windows and macOS versions on GitHub and runs `--self-test` on each, for every pull request to `main` and every push that changes the packaging.

To try the desktop mode without building it, run `python -m backend.app.desktop`. It uses your real data folder (see the README's "Your Data"); set `JOBTRACK_DATA_DIR` to use another folder.

## Releasing

1. Update `VERSION` in `packaging/jobtrack.spec`.
2. On GitHub, draft a new release with a tag such as `v0.2.0`, mark it as a pre-release while in beta, and publish it.
3. The `Desktop app` workflow builds both apps and attaches `JobTrack-Windows.exe` and `JobTrack-macOS.zip` to the release, usually within 15 minutes.

The builds are not code-signed, so first launch shows an "unknown developer" warning; the README explains how to get past it.

## Questions?

Open an issue or reach out to the maintainer.
