@echo off
chcp 65001 >nul
setlocal EnableDelayedExpansion

echo.
echo ==========================================
echo     JobTrack - AI Job Application Tracker
echo ==========================================
echo.

:: Check if .env file exists and has an API key
set "HAS_KEY=0"
if exist .env (
    for /f "tokens=1,* delims==" %%a in (.env) do (
        if "%%a"=="ANTHROPIC_API_KEY" (
            set "KEY_VALUE=%%b"
            if defined KEY_VALUE (
                echo %%b | findstr /B "sk-ant" >nul 2>&1
                if !errorlevel! equ 0 (
                    set "HAS_KEY=1"
                    echo [OK] API key found
                )
            )
        )
    )
)

:: If no valid API key, prompt the user
if "!HAS_KEY!"=="0" (
    echo ============================================
    echo   SETUP - Anthropic API Key
    echo ============================================
    echo.
    echo JobTrack uses Claude AI to analyze resumes,
    echo generate cover letters and import job postings.
    echo.
    echo Get your API key at:
    echo   https://platform.claude.com/settings/keys
    echo.
    echo Job tracking works without a key; only the AI
    echo features need one.
    echo.
    echo ============================================
    echo.
    
    set /p "API_KEY=Paste your API key (starts with sk-ant-), or press Enter to skip: "
    
    if defined API_KEY (
        echo !API_KEY! | findstr /B "sk-ant" >nul 2>&1
        if !errorlevel! equ 0 (
            call :save_api_key
            echo.
            echo [OK] API key saved!
            echo.
        ) else (
            echo.
            echo [WARNING] Key doesn't look valid - should start with sk-ant
            echo           Saving anyway...
            call :save_api_key
            echo.
        )
    ) else (
        echo.
        echo [INFO] No API key entered. AI features are disabled.
        echo        Run start.bat again to add a key later.
        echo.
    )
)

:: Check if Python is installed
echo.
echo [CHECK] Looking for Python...
python --version >nul 2>&1
if errorlevel 1 (
    echo.
    echo [ERROR] Python is not installed or not in PATH.
    echo.
    echo Please install Python from: https://www.python.org/downloads/
    echo Make sure to check "Add Python to PATH" during installation.
    echo.
    pause
    exit /b 1
)
python --version
python -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>&1
if errorlevel 1 (
    echo.
    echo [ERROR] JobTrack needs Python 3.11 or newer.
    echo         Install a newer version from https://www.python.org/downloads/
    echo.
    pause
    exit /b 1
)
echo [OK] Python found!

:: Keep JobTrack's packages in a private environment (.venv) instead of the
:: system Python, where they could clash with other programs or need admin rights.
set "VENV_PY=.venv\Scripts\python.exe"
if not exist "%VENV_PY%" (
    echo.
    echo [SETUP] Creating a private Python environment in .venv ...
    python -m venv .venv
    if errorlevel 1 (
        echo.
        echo [ERROR] Could not create the Python environment.
        echo.
        pause
        exit /b 1
    )
)

:: Install dependencies on first run and whenever requirements.txt changes.
:: Only what the app needs to run; developers use requirements-dev.txt.
fc /b requirements.txt .venv\requirements.installed >nul 2>&1
if errorlevel 1 (
    echo.
    echo [SETUP] Installing dependencies - this may take a minute...
    "%VENV_PY%" -m pip install -r requirements.txt
    if errorlevel 1 (
        echo.
        echo [ERROR] Failed to install dependencies.
        echo         Delete the .venv folder and run start.bat again.
        echo.
        pause
        exit /b 1
    )
    copy /y requirements.txt .venv\requirements.installed >nul
    echo.
    echo [OK] Dependencies installed!
)

echo.
echo ==========================================
echo     Starting JobTrack...
echo ==========================================
echo.
echo Open your browser to: http://localhost:8000
echo.
echo To stop: Close this window or press Ctrl+C
echo ==========================================
echo.

:: Start the server
"%VENV_PY%" -m uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000

:: If we get here, the server stopped or crashed
echo.
echo ==========================================
echo Server stopped or encountered an error.
echo ==========================================
echo.
pause
exit /b 0


:: Save API_KEY to .env, replacing any earlier key and keeping every other setting
:save_api_key
if exist .env (
    findstr /V /B /C:"ANTHROPIC_API_KEY=" .env > .env.tmp
    move /Y .env.tmp .env >nul
)
>>.env echo ANTHROPIC_API_KEY=!API_KEY!
exit /b 0
