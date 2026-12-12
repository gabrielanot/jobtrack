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

## 🚀 Quick Start

### Windows
```
Double-click start.bat
```
### Run on Your Computer

#### What You'll Need

1. **Python** (version 3.11 or newer)
   - Download from: https://www.python.org/downloads/
   - ⚠️ During installation, check ✅ **"Add Python to PATH"**

2. **Anthropic API Key** (for AI features)
   - Sign up at: https://console.anthropic.com/
   - Create an API key (they offer free credits to start)

#### Step-by-Step Setup

**Windows:**
1. Download this project (green "Code" button → "Download ZIP")
2. Extract the ZIP file to a folder
3. Double-click `start.bat`
4. Enter your API key when asked (first time only)
5. Open http://localhost:8000 in your browser

**Mac/Linux:**
1. Download this project
2. Open Terminal in the project folder
3. Run: `chmod +x start.sh && ./start.sh`
4. Enter your API key when asked (first time only), or press Enter to skip and use job tracking without the AI features
5. Open http://localhost:8000 in your browser

To change the key later, run `./start.sh setup`.

### Run with Docker

This is the recommended way to run JobTrack if you have Docker installed, as it simplifies setup and dependency management.

#### Prerequisites

1.  **Docker Desktop**
    -   Download and install from: https://www.docker.com/products/docker-desktop/

#### Step-by-Step Setup

1.  **Clone the repository**
    ```bash
    git clone https://github.com/gabrielanot/jobtrack.git
    cd jobtrack
    ```

2.  **Create a `.env` file**
    In the root of the project, create a file named `.env` and add your Anthropic API key to it:
    ```
    ANTHROPIC_API_KEY=your-api-key-here
    ```
    You can get one at: https://console.anthropic.com/ (free credits available).

3.  **Build and run the application**
    From the project root directory, run the following command to build the Docker image and start the container in detached mode:
    ```bash
    docker-compose up --build -d
    ```

4.  **Access the application**
    Once the container is running, open your web browser and go to:
    ```
    http://localhost:8000
    ```

---

## 📖 How to Use

### Adding Jobs

1. Click **"Jobs"** in the sidebar
2. Click **"Add Job"** button
3. Fill in the company, position, and other details
4. Click **"Save"**

### Tracking the Hiring Process

1. In **"Jobs"**, change a job's status as it moves forward: Wishlist → Applied → Screening → Interviewing → Offer → Accepted. Use Declined, Rejected, Withdrawn or Ghosted to close an application.
2. The **Applied** date is filled in automatically the first time a status shows you have applied. Click **"Edit"** to correct or backdate it.
3. Click **"Details"** on a job to:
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

## ❓ FAQ

### Is my data private?
Yes! Everything runs on your computer. Your resumes and job data are stored locally and never sent anywhere except to the AI for analysis (when you click analyze/generate).

### Do I need to pay for the AI?
Anthropic offers free credits when you sign up. For typical job searching, this should last a while. After that, it's pay-as-you-go (usually a few cents per analysis).

### The ATS score seems low - is that bad?
Not necessarily! The score shows keyword match percentage. Even 60-70% can be good, but the advice is to reach 85%. Focus on the "missing keywords" and suggestions to improve.

### Can I use this offline?
Job tracking and resume storage work offline. AI features (ATS analysis, cover letter generation) require internet.

### Something's not working!
1. Make sure Python is installed: Open terminal/command prompt and type `python --version`
2. Check your API key is correct in the `.env` file
3. As a last resort, delete the database file and restart. **This erases all your data.** The file is `jobtrack.db` in the project folder, or `data/jobtrack.db` when running with Docker
4. [Report a bug](https://github.com/gabrielanot/jobtrack/issues)

---

## ⚙️ Configuration

Settings are read from a `.env` file in the project folder (see `.env.example`):

| Variable | Default | Purpose |
|----------|---------|---------|
| `ANTHROPIC_API_KEY` | - | Enables the AI features (ATS analysis, cover letters, URL import). Job tracking works without it. |
| `ANTHROPIC_MODEL` | `claude-opus-5-5` | Claude model used for the AI features. `claude-sonnet-5-5` costs less per request. |
| `DATABASE_PATH` | `jobtrack.db` | Where the SQLite database is stored. |
| `UPLOAD_DIR` | `uploads/resumes` | Where uploaded resume files are stored. |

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
│       ├── ats_service.py    # Claude AI features
│       ├── file_service.py   # Resume parsing
│       └── routers/          # API endpoints, one module per resource
├── frontend/
│   ├── index.html            # Page markup (served at /)
│   ├── styles.css            # Design tokens, light and dark themes (served at /static)
│   └── app.js                # Routing, rendering and API calls (served at /static)
├── tests/                    # API and database tests
├── start.bat                 # Windows launcher
├── start.sh                  # Mac/Linux launcher
└── requirements.txt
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
