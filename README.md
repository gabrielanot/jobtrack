# 💼 JobTrack

**Your AI-powered job application tracker**

Track job applications, analyze your resume against job descriptions, and generate tailored cover letters - all in one place.

---

## ✨ Features

- **📋 Job Tracking** - Track applications through every stage, from wishlist to accepted offer, with inline status editing
- **🗓️ Interviews & Contacts** - Log interview rounds with their outcome, and the recruiters and hiring managers for each job
- **📈 Pipeline Insights** - Automatic applied dates, a status timeline per job, and a funnel showing how many applications reach each step
- **🔗 URL Import** - Paste a job URL to auto-extract company, position, location, and description
- **📄 Resume Management** - Upload PDF, DOCX, or TXT resumes with automatic text extraction, and see each one's last match score
- **🎯 ATS Analyzer** - Check how well your resume matches a job description
- **✉️ Cover Letter Generator** - Generate personalized cover letters with AI
- **📊 Dashboard** - Track your progress with visual statistics
- **🖥️ Desktop App** - Download and double-click, nothing else to install. Your data stays on your computer.

## ⬇️ Download the App

The desktop app is the easiest way to use JobTrack: no Python, no terminal. It is in **beta**.

1. Open the [latest release](https://github.com/gabrielanot/jobtrack/releases/latest) and download the file for your computer:
   - **Windows:** `JobTrack-Windows.exe`
   - **Mac:** `JobTrack-macOS.zip` (Macs with Apple silicon: M1 or newer)
2. Open it:
   - **Windows:** double-click `JobTrack-Windows.exe`. You can keep it anywhere, for example on your desktop.
   - **Mac:** double-click the zip file to get `JobTrack.app`, drag it into your Applications folder, then double-click it.
3. The first time, your computer warns you about it. See [the warning on first launch](#the-warning-on-first-launch) below.

JobTrack opens in its own window, like any other program. Closing the window quits JobTrack. Opening the app again while it runs brings the window back.

On the first start, a short welcome on the Dashboard walks you through the first steps.

To use the AI features, open **Settings** in JobTrack and paste your Anthropic API key (see [Do I need to pay for the AI?](#do-i-need-to-pay-for-the-ai)).

### The warning on first launch

JobTrack is a free, open-source project. Its downloads are not signed with a paid developer certificate, so Windows and macOS can't confirm who made them and warn you the first time you open the app. You only need to do this once.

**Windows**
- If your browser says the file isn't commonly downloaded, choose **Keep**.
- When "Windows protected your PC" appears, click **More info**, then **Run anyway**.

**Mac**
1. Double-click `JobTrack.app`. macOS says it can't verify the app. Click **Done** (not Move to Trash).
2. Open **System Settings** → **Privacy & Security**, scroll down, and click **Open Anyway** next to the message about JobTrack.
3. Confirm with **Open Anyway** and your password if asked.

If you'd rather not run an unsigned app, you can [run JobTrack from its source code](#-run-from-the-source-code) instead: the code you run is the code you can read here.

## 💻 Run from the Source Code

For people comfortable with a terminal, or on a computer the desktop app doesn't support yet (Linux, older Intel Macs). The launcher scripts set everything up. If you already use Docker, see [Run with Docker](#run-with-docker).

### What You'll Need

1. **Python** (version 3.11 or newer)
   - Download from: https://www.python.org/downloads/
   - ⚠️ On Windows, check ✅ **"Add Python to PATH"** during installation

2. **Anthropic API key** (optional)
   - Only the AI features need it: ATS analysis, cover letters and URL import. Job tracking, interviews and contacts work without one.
   - Create a key at: https://platform.claude.com/settings/keys
   - Usage is billed by Anthropic; see [Do I need to pay for the AI?](#do-i-need-to-pay-for-the-ai)

### Run on Your Computer

**Windows:**
1. Download this project (green "Code" button → "Download ZIP")
2. Extract the ZIP file to a folder
3. Double-click `start.bat`
4. Paste your API key when asked, or press Enter to skip it
5. Open http://localhost:8000 in your browser

**Mac/Linux:**
1. Download this project (green "Code" button → "Download ZIP") and extract it
2. Open Terminal in the project folder
3. Run: `bash start.sh`
4. Paste your API key when asked, or press Enter to skip it
5. Open http://localhost:8000 in your browser

The first start takes a minute while it installs what JobTrack needs into a `.venv` folder inside the project. Nothing is installed into your system Python, so it works however old your other Python packages are, and needs no administrator rights.

Keep the terminal window open while you use JobTrack. To stop it, press Ctrl+C in that window or close it. To add an API key later, run the launcher again and paste it when asked. To change a saved key, edit the `.env` file in the project folder, or run `bash start.sh setup` on Mac/Linux.

### Run with Docker

Use this if you already have [Docker Desktop](https://www.docker.com/products/docker-desktop/) installed; you then don't need Python.

1.  **Clone the repository**
    ```bash
    git clone https://github.com/gabrielanot/jobtrack.git
    cd jobtrack
    ```

2.  **Create a `.env` file**
    In the root of the project, create a file named `.env`. To use the AI features, add your Anthropic API key to it:
    ```
    ANTHROPIC_API_KEY=your-api-key-here
    ```
    The file must exist, but it can be left empty if you only want job tracking.

3.  **Build and run the application**
    ```bash
    docker-compose up --build -d
    ```

4.  **Open** http://localhost:8000 in your browser

To stop it, run `docker-compose down`.

The container runs JobTrack as an unprivileged user (`jobtrack`, uid 10001), not as root. When it starts, it makes that user the owner of the `data` and `uploads/resumes` folders and the files directly in them, including files an older version created as root. On Linux this ownership shows on the host too, so you may need `sudo` to change or delete those files outside Docker.

To avoid that on a Linux host, run it as your own user instead: add `PUID` and `PGID` to `.env` with the values `id -u` and `id -g` show (for example `PUID=1000` and `PGID=1000`), then run `docker-compose up -d` again. The folders and the files directly in them, including ones owned by 10001 before, then become yours. Set both or neither; `0` (root) is refused and the container stops with a message. On Docker Desktop (Mac, Windows) you don't need them.

---

## 📖 How to Use

### Your First Job in Five Minutes

1. Click **"Jobs"** in the sidebar, then **"Add Job"**. Only the company and position are required. Click **"Save"**.
2. When you apply, change the job's status from **Wishlist** to **Applied** using the menu in its row. The **Applied** date fills in by itself.
3. When you hear back, click **"Open"** on the job. Add the interview (date and type) and the recruiter as a contact.
4. After the interview, set its outcome in the same view and move the job's status forward.
5. Open the **Dashboard** to see your upcoming interviews and how far your applications get.

The sections below cover each part in more detail.

### Adding Jobs

1. Click **"Jobs"** in the sidebar
2. Click **"Add Job"** button
3. Fill in the company, position, and other details
4. Click **"Save"**

### Tracking the Hiring Process

1. In **"Jobs"**, change a job's status as it moves forward: Wishlist → Applied → Screening → Interviewing → Offer → Accepted. Use Declined, Rejected, Withdrawn or Ghosted to close an application.
2. The **Applied** date is filled in automatically the first time a status shows you have applied. Click **"Edit"** to correct or backdate it.
3. Click **"Open"** on a job to:
   - log each **interview** (date, type, notes) and record its outcome afterwards
   - keep the **contacts** for that job (recruiter, hiring manager, ...)
   - see the **status timeline**: every status change and when it happened
4. The **Dashboard** shows your upcoming interviews and the **application funnel**: how many applications ever reached each step, and the conversion from the step before.

### Uploading Your Resume

1. Click **"Resumes"** in the sidebar
2. Drag and drop your resume file (PDF, DOCX, or TXT)
3. Wait for it to upload and extract the text
4. Your resume is now saved and ready to use!

### Analyzing Your Resume (ATS Score)

1. Click **"ATS Analyzer"** in the sidebar
2. Paste your resume text (or click "Use for ATS" on a saved resume)
3. Paste the job description
4. Click **"Analyze Match"**
5. See your score, missing keywords, and suggestions!

### Generating a Cover Letter

1. Click **"Cover Letter"** in the sidebar
2. Enter the company name
3. Paste your resume and the job description
4. Choose a tone (Professional, Enthusiastic, or Conversational)
5. Click **"Generate Cover Letter"**
6. Copy and customize as needed!

---

## 💾 Your Data

Everything you enter stays on your computer. **Settings** in JobTrack shows exactly where.

**Desktop app:** everything is in one folder. Click **Open data folder** in JobTrack's **Settings** to see it.

| Computer | Data folder |
|----------|-------------|
| Windows | `%APPDATA%\JobTrack` (usually `C:\Users\<you>\AppData\Roaming\JobTrack`) |
| Mac | `~/Library/Application Support/JobTrack` |

**From the source code:**

| What | Where | With Docker |
|------|-------|-------------|
| Jobs, interviews, contacts, status history, resume text | `jobtrack.db` | `data/jobtrack.db` |
| Uploaded resume files | `uploads/resumes/` | `uploads/resumes/` |
| API key saved in Settings | `settings.json` | `data/settings.json` |

**Back up:** quit JobTrack, then copy the data folder (desktop app), or `jobtrack.db`, `settings.json` and the `uploads` folder (source code), somewhere safe.

**Update to a new version:** desktop app: download the new version and open it; your data folder stays where it is. Source code: download the new version into a new folder, copy `jobtrack.db`, `settings.json`, the `uploads` folder and `.env` into it, and start it as usual (or run `git pull` if you cloned it). Either way, the data is upgraded automatically on the next start, so keep a backup until you have checked the new version.

**Start over:** quit JobTrack and delete `jobtrack.db` (in the data folder for the desktop app). This erases all your jobs.

---

## ❓ FAQ

### Is my data private?
Everything runs on your computer. Your resumes and job data are stored locally (see [Your Data](#-your-data)) and are only sent to Anthropic's AI when you click analyze, generate or import.

JobTrack has no login. The desktop app only answers on your own computer. The launcher scripts make it reachable from other devices on the same network, so use them on a network you trust.

### Do I need to pay for the AI?
Job tracking is free and needs no account. The AI features use your own Anthropic API key and are billed by Anthropic per use. What each analysis or cover letter costs depends on the model and on how long your resume and the job description are; see [Anthropic's pricing](https://platform.claude.com/docs/en/about-claude/pricing).

To use the AI features, create a key at https://platform.claude.com/settings/keys and paste it in JobTrack's **Settings**. JobTrack checks it with Anthropic before saving it.

When running from the source code, you can spend less by setting `ANTHROPIC_MODEL=claude-sonnet-5-5` in the `.env` file. It costs about half as much per request as the default model.

### The ATS score seems low - is that bad?
Not necessarily! The score shows keyword match percentage. Even 60-70% can be good, but the advice is to reach 85%. Focus on the "missing keywords" and suggestions to improve.

### Can I use this offline?
Job tracking and resume storage work offline. AI features (ATS analysis, cover letter generation) require internet.

### Something's not working!
**Desktop app**
1. If the AI features fail, open **Settings** and check the status line and your key.
2. If JobTrack doesn't open or shows an error, look at `jobtrack.log` in the data folder (see [Your Data](#-your-data)) and attach it to your bug report.

**From the source code**
1. Make sure Python 3.11 or newer is installed: open a terminal/command prompt and type `python --version` (`python3 --version` on Mac/Linux)
2. If the AI features fail, open **Settings** and check the status line and your key
3. If installing fails, delete the `.venv` folder inside the project and start the launcher again
4. As a last resort, delete the database file and restart. **This erases all your data.** The file is `jobtrack.db` in the project folder, or `data/jobtrack.db` when running with Docker

[Report a bug](https://github.com/gabrielanot/jobtrack/issues)

---

## ⚙️ Configuration

The API key is normally set in JobTrack's **Settings** page. When running from the source code, settings can also be read from a `.env` file in the project folder (see `.env.example`):

| Variable | Default | Purpose |
|----------|---------|---------|
| `ANTHROPIC_API_KEY` | - | Enables the AI features (ATS analysis, cover letters, URL import). Job tracking works without it. A key saved in Settings takes precedence. |
| `ANTHROPIC_MODEL` | `claude-opus-5-5` | Claude model used for the AI features: `claude-opus-5-5`, `claude-opus-5`, `claude-sonnet-5-5`, `claude-fable-5-2` or `claude-fable-5-1`. `claude-sonnet-5-5` costs less per request. With any other value the AI features are off (Settings says why) and job tracking keeps working. |
| `JOBTRACK_AI_RATE_LIMIT` | `20` | How many requests to Anthropic (analyses, cover letters, imports, API key checks) are allowed in any rolling window; more get "429 Too Many Requests". Requests refused before reaching Anthropic do not count. `0` turns the limit off. An invalid value is reported as a warning at startup and the default is used. |
| `JOBTRACK_AI_RATE_WINDOW_SECONDS` | `60` | The length of that window, in seconds (at least 1; an invalid value falls back to the default, with a warning). |
| `DATABASE_PATH` | `jobtrack.db` | Where the SQLite database is stored. |
| `UPLOAD_DIR` | `uploads/resumes` | Where uploaded resume files are stored. |
| `SETTINGS_PATH` | `settings.json` next to the database | Where the API key saved in Settings is stored. |

## 📁 Project Structure

```
jobtrack/
├── backend/
│   └── app/
│       ├── main.py           # App setup: routers, error handling, frontend
│       ├── config.py         # Settings read from the environment
│       ├── database.py       # SQLite connection and schema migrations
│       ├── domain.py         # Stages, interview types and outcomes
│       ├── models.py         # Request/response models
│       ├── crud.py           # Shared SQL helpers
│       ├── tracking.py       # Status history and funnel statistics
│       ├── rate_limit.py     # Limit on AI requests
│       ├── ats_service.py    # Claude AI features
│       ├── file_service.py   # Resume parsing
│       ├── user_settings.py  # Settings saved from the app (API key)
│       ├── desktop.py        # Desktop app: data folder, window, self-test
│       └── routers/          # API endpoints, one module per resource
├── frontend/
│   ├── index.html            # Page markup (served at /)
│   ├── styles.css            # Design tokens, light and dark themes (served at /static)
│   └── app.js                # Routing, rendering and API calls (served at /static)
├── packaging/                # Desktop app build recipe (PyInstaller)
├── tests/                    # API and database tests
├── start.bat                 # Windows launcher
├── start.sh                  # Mac/Linux launcher
├── requirements.txt          # What the app needs to run
└── requirements-dev.txt      # Plus the test and lint tools
```

## 🛠️ Manual Setup

1. **Clone the repository**
   ```bash
   git clone https://github.com/gabrielanot/jobtrack.git
   cd jobtrack
   ```

2. **Create virtual environment**
   ```bash
   python -m venv .venv
   source .venv/bin/activate  # Mac/Linux
   .venv\Scripts\activate     # Windows
   ```

3. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

4. **Run the application**
   ```bash
   python -m uvicorn backend.app.main:app --reload
   ```

5. **Open** http://localhost:8000

## 🧪 Development

```bash
pip install -r requirements-dev.txt    # the app's dependencies plus pytest and ruff
pytest tests/ -v                       # run the tests
ruff check backend/ tests/             # lint
ruff format backend/ tests/            # format
```

The database schema is versioned. To change it, append a new entry to `MIGRATIONS` in `backend/app/database.py`; existing databases are upgraded automatically at startup. Never edit a migration that has been released.

Stages, interview types and outcomes are defined once in `backend/app/domain.py` and served to the frontend through `/api/meta`.

## 📝 API Endpoints

Interactive documentation is available at http://localhost:8000/docs while the app is running.

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/jobs` | GET, POST | List/create jobs |
| `/api/jobs/{id}` | GET, PUT, DELETE | Get/update/delete job |
| `/api/jobs/{id}/history` | GET | Status changes of a job, oldest first |
| `/api/jobs/{id}/interviews` | GET, POST | List/add interviews of a job |
| `/api/interviews` | GET | Interviews across all jobs (`scheduled_from` for upcoming ones) |
| `/api/interviews/{id}` | PUT, DELETE | Update/delete interview |
| `/api/jobs/{id}/contacts` | GET, POST | List/add contacts of a job |
| `/api/contacts/{id}` | PUT, DELETE | Update/delete contact |
| `/api/stats` | GET | Counts by status, recent activity and the application funnel |
| `/api/meta` | GET | Allowed stages, interview types and outcomes |
| `/api/settings` | GET | AI setup status and the data folder |
| `/api/settings/api-key` | PUT, DELETE | Check and save, or remove, the Anthropic API key |
| `/api/resumes` | GET, POST | List/create resumes |
| `/api/resumes/upload` | POST | Upload resume file |
| `/api/resumes/{id}/content` | GET | Get resume text |
| `/api/resumes/{id}` | DELETE | Delete a resume and its stored file |
| `/api/analyze-ats` | POST | Analyze resume vs job |
| `/api/generate-cover-letter` | POST | Generate cover letter |
| `/api/ats/extract-from-url` | POST | Extract job from URL |

## 🤝 Contributing

This is an open-source learning project! Contributions welcome.

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Submit a pull request

## 📄 License

MIT License - feel free to use and modify!

## 🐛 Issues & Feedback

Found a bug or have a suggestion? [Open an issue](https://github.com/gabrielanot/jobtrack/issues)

---

Made with ❤️ for job seekers everywhere
