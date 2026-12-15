#!/bin/bash

echo ""
echo "=========================================="
echo "    JobTrack - AI Job Application Tracker"
echo "=========================================="
echo ""

# True when .env holds a non-empty API key
has_api_key() {
    [ -f .env ] && grep -q '^ANTHROPIC_API_KEY=..*' .env
}

# Ask for the Anthropic API key and save it to .env, keeping any other settings
setup_api_key() {
    echo "============================================"
    echo "  SETUP - Anthropic API Key"
    echo "============================================"
    echo ""
    echo "JobTrack uses Claude AI to analyze resumes,"
    echo "generate cover letters and import job postings."
    echo ""
    echo "Get your API key at:"
    echo "  https://platform.claude.com/settings/keys"
    echo ""
    echo "Job tracking works without a key; only the AI"
    echo "features need one."
    echo "============================================"
    echo ""

    read -r -p "Paste your API key (starts with sk-ant-), or press Enter to skip: " API_KEY

    if [ -z "$API_KEY" ]; then
        echo ""
        echo "[INFO] No API key entered. AI features are disabled."
        echo "       Run \"./start.sh setup\" to add a key later."
        echo ""
        return
    fi

    case "$API_KEY" in
        sk-ant-*) ;;
        *) echo ""; echo "[WARNING] Key doesn't look valid - it should start with sk-ant-. Saving anyway." ;;
    esac

    if [ -f .env ]; then
        grep -v '^ANTHROPIC_API_KEY=' .env > .env.tmp
        mv .env.tmp .env
    fi
    echo "ANTHROPIC_API_KEY=$API_KEY" >> .env
    echo ""
    echo "[OK] API key saved!"
    echo ""
}

# Ask on first run, or whenever the user wants to change the key
if [ "$1" = "setup" ] || [ "$1" = "config" ] || [ "$1" = "reset" ]; then
    setup_api_key
elif has_api_key; then
    echo "[OK] API key found"
else
    setup_api_key
fi

# Check if Python is installed
echo "[CHECK] Looking for Python..."
if ! command -v python3 &> /dev/null; then
    echo ""
    echo "[ERROR] Python 3 is not installed."
    echo ""
    echo "Install it with:"
    echo "  macOS: brew install python3"
    echo "  Ubuntu: sudo apt install python3 python3-pip"
    echo ""
    exit 1
fi
python3 --version
if ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))'; then
    echo ""
    echo "[ERROR] JobTrack needs Python 3.11 or newer."
    echo ""
    echo "Install a newer version from https://www.python.org/downloads/"
    echo "  macOS: brew install python3"
    echo ""
    exit 1
fi
echo "[OK] Python found!"

# Keep JobTrack's packages in a private environment (.venv) instead of
# installing them system-wide, which recent macOS and Linux Pythons refuse.
VENV_DIR=".venv"
PYTHON="$VENV_DIR/bin/python"
if [ ! -x "$PYTHON" ]; then
    echo ""
    echo "[SETUP] Creating a private Python environment in $VENV_DIR ..."
    if ! python3 -m venv "$VENV_DIR"; then
        echo ""
        echo "[ERROR] Could not create the Python environment."
        echo ""
        echo "  Ubuntu/Debian: sudo apt install python3-venv"
        echo ""
        exit 1
    fi
fi

# Install dependencies on first run and whenever requirements.txt changes.
# Only what the app needs to run; developers use requirements-dev.txt.
DEPS_MARKER="$VENV_DIR/.deps_installed"
if [ ! -f "$DEPS_MARKER" ] || [ requirements.txt -nt "$DEPS_MARKER" ]; then
    echo ""
    echo "[SETUP] Installing dependencies - this may take a minute..."
    if ! "$PYTHON" -m pip install -r requirements.txt; then
        echo ""
        echo "[ERROR] Failed to install dependencies."
        echo ""
        exit 1
    fi
    touch "$DEPS_MARKER"
    echo ""
    echo "[OK] Dependencies installed!"
fi

echo ""
echo "=========================================="
echo "    Starting JobTrack..."
echo "=========================================="
echo ""
echo "Open your browser to: http://localhost:8000"
echo ""
echo "To stop: Press Ctrl+C"
echo "To change your API key: Run \"./start.sh setup\""
echo "=========================================="
echo ""

# Start the server
"$PYTHON" -m uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000

echo ""
echo "Server stopped."