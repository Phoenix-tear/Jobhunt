# Jobhunt Tester & Friend Guide

Welcome to Jobhunt! This guide walks you through setting up and testing Jobhunt on your computer (Windows, macOS, or Linux). Jobhunt is a local-first, privacy-respecting career assistant that ingests software engineering postings, filters out irrelevant roles using strict deterministic rules, and tailors ATS-compliant 1-page LaTeX resumes.

---

## 1. Prerequisites (Check Before You Begin)

1. **Git:** Installed and available on your PATH.
2. **Python:** Version **3.12 or newer** ([python.org/downloads](https://www.python.org/downloads/)).
3. **Node.js:** Version **22.12 or newer (Node 22 LTS)** ([nodejs.org](https://nodejs.org/)).
4. *(Optional)* **Ollama:** If you want offline vector embeddings ([ollama.com](https://ollama.com/)). If you don't have Ollama or a GPU, Jobhunt runs seamlessly using the free Gemini tier or pure offline mode.

---

## 2. One-Command Setup

Open your terminal or PowerShell and run:

### Windows (PowerShell)
```powershell
git clone <repo-url> jobhunt
cd jobhunt
.\scripts\setup.ps1
```

### macOS / Linux (Terminal)
```bash
git clone <repo-url> jobhunt
cd jobhunt
./scripts/setup.sh
```

### What Setup Does Automatically:
- Creates an isolated Python virtual environment (`.venv`).
- Installs pinned dependencies from `requirements.lock` (no massive torch/scipy packages required).
- Builds the modern React/Vite web frontend (`npm ci && npm run build`).
- Automatically downloads and validates the Tectonic LaTeX engine into `tools/tectonic/`.
- Runs `jobhunt doctor` to verify your environment.
- Does not open a browser or start a server. Run `start.ps1` / `start.sh` next: it uses port 8000, or the next free port up to 8010, prints the real URL and opens only its own server (`-NoBrowser` / `--no-browser` to skip).

---

## 3. Starting Jobhunt

Whenever you want to use Jobhunt later:
- **Windows:** `.\scripts\start.ps1`
- **macOS / Linux:** `./scripts/start.sh`
- Or directly via CLI: `.venv/bin/python -m jobhunt serve` (Windows: `.\.venv\Scripts\python.exe -m jobhunt serve`)

Visit the URL the start script prints (**`http://localhost:8000`** unless that port was busy)

---

## 4. The 10-Step Setup Wizard Walkthrough

When you first open `http://localhost:8000/setup`, the interactive wizard will guide you through:

1. **Welcome & Mode:** Choose between **"Set Up My Own Job Hunt"** or **"Explore Interactive Demo"** (pre-loaded with synthetic candidate Alex Chen and sample jobs).
2. **Gemini API Key (Optional):** Enter a Gemini API key or choose pure offline mode ($0 cost).
3. **Budget:** Select Free Tier ($0/month) or Paid ($5.00/month cap, 60 calls/day), or configure custom limits.
4. **Resumes:** Upload your base LaTeX (`.tex`) resume. Automatically detects template style and validates 1-page compilation with Tectonic.
5. **Facts Review:** Review accomplishments and skills extracted from your resume; tick the verified facts permitted in tailored resumes.
6. **Target Profile:** Configure role families, target titles, career stage, and location preferences.
7. **Job Sources:** Select active sources (Greenhouse, Lever, Workable, Jobbio, etc.) with pre-filtering rules.
8. **Schedule:** Choose your scheduler backend (`in_app` default, `windows_task_scheduler` on Windows, or `macos_launchd` on macOS) and run times.
9. **Gmail (Optional):** Connect read-only Gmail alert ingestion, or skip.
10. **Ready to Hunt (Finish):** Launches the 15-minute background ingestion run so you can start exploring immediately.

---

## 5. 30-Minute Tester Checklist

Try these features to verify everything works smoothly:

- [ ] **Projects & Fact Extraction (v18a):** Open the **Projects** tab. Create or edit a project, write a detailed write-up with metrics and challenges, and click **Suggest facts from this project** or **Split into candidate sentences**. Review and approve candidate facts side-by-side with source quotes, and verify they appear in your approved facts catalog.
- [ ] **Projects to a tailored resume (v18b):** On a throwaway copy of your data: (1) open **Projects** and write one project with real numbers; (2) click **Suggest facts**, approve the ones that look right and read any warnings; (3) open **Settings > Tailoring**, choose **Dynamic** (it is disabled with a reason if your base resume cannot supply a block style) and save; (4) open a target job and click **Tailor**; (5) on **Resumes** check that every bullet has a reason and the PDF is one page, then **Lock** one fact and **Exclude** another and click **Re-tailor with these choices**; (6) click **Compare with classic**; (7) under **Evidence gaps** click **Add a fact** for a missing requirement and confirm the note says the resume will not claim it until a fact exists. Set the mode back to **Classic** to confirm nothing else changed.
- [ ] **System Health:** Run `jobhunt doctor` in your terminal or visit the **Health** tab in the UI. All required checks should show green `[OK]`.
- [ ] **Board Navigation:** Open the **Jobs** page. Filter by category (Target, Maybe, Excluded) and verify location filtering matches your preference.
- [ ] **Resume Tailoring:** Click any target job, open the **Tailor Resume** panel, and click **Preview / Tailor**. Check that the resulting PDF is exactly 1 page and retains all your factual accomplishments.
- [ ] **Tracker & Applications:** Move a job from "Target" to "Applied" on the **Tracker** Kanban board. Add a note or follow-up date.
- [ ] **Scheduler Verification:** Run `jobhunt schedule-status` to inspect your active backend and next scheduled run.

### Projects & Verifiable Facts (v18a)
- **Top-Level Navigation:** Access **Projects** from the header or after the Facts step in the onboarding wizard.
- **Detailed Descriptions:** Store unlimited projects with structured metadata (title, slug, role, dates, stack, priority, flagship status) and in-depth write-ups up to 20,000 characters. Autosaved locally in browser storage.
- **Strict Deterministic Verification:** Proposes candidates via Gemini (**Suggest facts from this project**) or deterministic sentence splitting (**Split into candidate sentences**). Every candidate is verified against source text (verbatim quote match, number/metric check, technology alias match, claim word verification, past tense action verb check, duplicate suppression). Approve candidates individually or with **Approve All Valid**.
- **Classic vs Dynamic Tailoring & Compare with classic (v18b):** Approved facts keep provenance (`source = project:<id>`) and feed cover letters, application answers, summaries and bullets. Under **Settings > Tailoring**, **classic** (default for existing profiles) keeps your base template structure unchanged, whereas **dynamic** (default for new profiles when a base resume supports it) selects from all approved facts and projects and prints new project blocks in your template's own style. On **Resumes**, **Compare with classic** builds throwaway side-by-side previews of both modes (no R-number stored) and **Evidence gaps** lists missing job requirements with an **Add a fact** shortcut.

### Gemini Key, Testing & Billing / Quota Errors (402 / 429)
- **Where the key comes from:** Save your API key in **Settings > Gemini** (written to `.secrets/gemini_api_key`). Precedence order is `.secrets/gemini_api_key` > `GEMINI_API_KEY` environment variable > `.env` > `config.local.yaml` > `config.yaml`.
- **How to test it:** Click **Test key** in **Settings > Gemini** to run a free read-only `models.list` check and verify every configured task model, or click **Send one tiny test request** to run a single small `generateContent` check through the budget guard (shows cost estimate first).
- **What 402 and 429 mean:**
  - **HTTP 402 (or 403 billing balance):** Your Google AI account's prepaid credits are depleted or billing has an outstanding balance. Add credits in Google AI Studio / Cloud billing, or switch to a free-tier Gemini key in **Settings > Gemini**.
  - **HTTP 429:** You hit Google's rate limit (requests per minute) or daily free-tier quota. Wait a few minutes or until the next day, or reduce daily call limits in **Settings > Budget**.
  - **App cap vs Google billing:** Jobhunt's own monthly USD cap (e.g. `$5.00/month` in **Settings > Budget**) only tracks local spend inside the app and is completely separate from Google's billing balance or quota. When Gemini fails with 402 or 429, Health, `jobhunt doctor`, and `morning-check` report it clearly while local features and deterministic tailoring keep working at $0.

---

## 6. Privacy & Local-First Architecture Guarantee

- **Zero Cloud Leakage:** All job postings, relevance verdicts, user labels, and resume profiles are stored in your local SQLite database at `data/jobhunt.sqlite3`.
- **Secrets Protection:** API keys and credentials live in `.secrets/` or `.env` and are strictly git-ignored.
- **Zero Telemetry:** Jobhunt does not send tracking events, telemetry, or analytics.

---

## 7. How to Update (`jobhunt upgrade`)

When new improvements are pushed to the repository:
```bash
git pull
jobhunt upgrade
```
`jobhunt upgrade` automatically:
1. Backs up your database to `data/backups/`.
2. Applies any additive database migrations safely.
3. Updates Python dependencies if `requirements.lock` changed.
4. Rebuilds the frontend web bundle if `web/` changed.

After updating, **restart the app** (`Ctrl+C` in the server window, then run `.\scripts\start.ps1` on Windows or `./scripts/start.sh` on macOS/Linux). The **Health** page shows the running commit and warns if you are still running old code.

### Laptops, Sleep, "Skipped" vs "Missed", and Gmail Tokens
- **Why sleeping laptops miss runs:** Scheduled tasks cannot run while the machine is off, hibernating without wake timers, or asleep. On Windows, if you want unattended nightly runs, set **Plugged in: Sleep = Never** and **When I close the lid (plugged in) = Do nothing**. New profiles default **Skip heavy tasks on battery** to on (**Settings > Schedule**) so a long run does not drain your laptop battery.
- **"Skipped" vs "Missed":** *Skipped* means an optional task was intentionally paused for a known reason (e.g., Gmail not configured or token expired) — it shows 0 missed runs and does not raise an alert. *Missed* means a scheduled run passed without succeeding; click **Run missed tasks now** on **Health** to catch up.
- **Gmail 7-day tokens:** Google Cloud projects left in **Testing** mode issue OAuth refresh tokens that expire every **7 days**. Run `jobhunt gmail-auth` to re-authorize, or set your OAuth consent screen publishing status to **In Production** for longer-lived personal tokens.

---

## 8. Reporting Bugs & Getting Help

If something looks wrong, run `jobhunt doctor --report` and send the generated `doctor_report.txt` file. The report is automatically scrubbed of all secrets, API keys, emails, phone numbers, home paths, and personal resume text, making it safe to share on GitHub issues (using the [Bug Report Template](.github/ISSUE_TEMPLATE/bug_report.md)) or with the maintainer.

---

## 9. 10-Question Tester Feedback Form

You can print this questionnaire at any time via `jobhunt feedback-template`:

1. **Environment:** What OS & architecture are you running? (e.g. macOS Sonoma M2, Windows 11 x64)
2. **Setup Script:** Did `setup.ps1` / `setup.sh` complete on the first try without errors?
3. **Setup Wizard:** Was the 10-step wizard easy to understand?
4. **Resume Format:** What LaTeX template did you test? Did Tectonic compile it cleanly to 1 page?
5. **Ingest Performance:** Did the quick initial ingest complete in the background while you explored?
6. **Relevance Gating:** Did the location and level screening match your expectations?
7. **Ranking & Matching:** How accurate were the top match scores?
8. **Tailoring Quality:** Were the tailored resume bullets concise, professional, and truthful?
9. **Scheduler:** Which scheduler backend did you choose (`in_app`, `windows_task_scheduler`, or `macos_launchd`)?
10. **Overall Rating (1-10):** What would make Jobhunt a daily essential tool for your search?

