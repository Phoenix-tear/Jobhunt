# jobhunt

**Local-first job discovery, relevance gating, ATS keyword alignment, no-fabrication resume tailoring, and job application tracker.**

> **First time here?** Read **[Getting started with jobhunt](docs/TESTER_GUIDE.md)** first — a one-page plain-language guide to installing, running the setup wizard, and daily use.

jobhunt aggregates open tech roles from public ATS platforms (Greenhouse, Lever, Workable, SmartRecruiters, Ashby), RSS/JSON feeds, and curated lists into a personal local SQLite database. It screens listings against your criteria, scores matching roles, tailors single-page LaTeX resumes strictly from verified facts you confirm (it never invents experience), and tracks applications in a modern web interface.

---

## Privacy Principles

- **100% Local Storage:** Everything lives on your machine in `data/jobhunt.sqlite3`. The `data/` and `.secrets/` folders are git-ignored and never committed or uploaded.
- **Zero Live Network Calls by Default:** Runs fully offline out of the box. No scraping of logged-in sites, no CAPTCHA bypassing, no login walls.
- **Strict PII Stripping:** When Gemini API is enabled for scoring or tailoring, profile text is stripped of candidate names, phone numbers, emails, and personal URLs before dispatch.
- **No Telemetry:** No analytics, tracking beacons, or third-party monitoring.

---

## System Requirements

- **Operating System:** Windows 10/11 or macOS 12+ (Intel & Apple Silicon) or Linux.
- **Python:** 3.12 or newer (3.12 and 3.13 are tested in CI; with `venv`).
- **Node.js:** 22.12 or newer (22 LTS; with `npm`, for building and testing the web frontend).
- **Optional Tools:**
  - **Tectonic:** Modern standalone LaTeX engine used to compile tailored 1-page resume PDFs. The setup script downloads it automatically for your OS/architecture into `tools/tectonic/`.
  - **Ollama:** Optional for offline vector embeddings (`mxbai-embed-large`) and optional local LLM triage. Apple Silicon Macs use Metal GPU acceleration automatically (8 GB RAM Macs should keep local LLM off).
  - **Gemini API Key:** Optional for cloud-based embeddings and AI scoring/tailoring suggestions. Pure offline mode ($0 cost) works without any API key.

---

## Quickstart (One Command Setup)

Clone the repository and run the setup script:

### Windows (PowerShell)
```powershell
git clone https://github.com/<your-username>/jobhunt.git
cd jobhunt
.\scripts\setup.ps1
.\scripts\start.ps1
```

### macOS / Linux (Terminal)
```bash
git clone https://github.com/<your-username>/jobhunt.git
cd jobhunt
chmod +x ./scripts/*.sh
./scripts/setup.sh
./scripts/start.sh
```

**What the setup script does:**
1. Creates an isolated virtual environment in `.venv`.
2. Installs pinned dependencies from `requirements.lock`.
3. Verifies Node.js >= 22.12 and builds the React web application (`npm ci && npm run build`).
4. Downloads and verifies the Tectonic LaTeX engine for your OS/architecture into `tools/tectonic/`.
5. Runs `jobhunt doctor` diagnostic checks.
6. Initializes `data/`. It never opens a browser or starts a server; `start.ps1` / `start.sh` do that on a free port (8000, else 8001-8010) and open the browser only on their own server (use `-NoBrowser` / `--no-browser` to skip).

---

## First-Run Setup Wizard

When you open `http://127.0.0.1:8000`, the 10-step onboarding wizard guides you through:

1. **Welcome & Mode:** Choose **Explore Demo Mode** to test immediately with synthetic persona Alex Chen (Waterloo '26) and pre-seeded sample jobs, or set up your personal job hunt.
2. **Gemini Key (Optional):** Enter a Gemini API key or choose pure offline mode ($0 cost).
3. **Budget:** Select Free Tier ($0/month) or Paid ($5.00/month cap, 60 calls/day), or configure custom daily limits.
4. **Resumes:** Upload your base LaTeX (`.tex`) resume. Detects template style (Jake's, Moderncv, Awesome-CV, etc.) and tests 1-page compilation with Tectonic.
5. **Facts Review:** Review accomplishments extracted from your resume and tick verified facts permitted in tailored output.
6. **Target Profile:** Choose role families, target titles, career stage, and location preferences.
7. **Job Sources:** Select active job board feeds and ATS sources with pre-filtering rules.
8. **Schedule:** Pick your scheduler backend (`in_app` default, `windows_task_scheduler` on Windows, or `macos_launchd` on macOS) and run times.
9. **Gmail (Optional):** Connect read-only Gmail alert ingestion, or skip.
10. **Ready to Hunt (Finish):** Launches the 15-minute background ingestion run so you can start exploring immediately.

---

## Daily Use

Start the server:
- Windows: `.\scripts\start.ps1`
- macOS / Linux: `./scripts/start.sh`

Access the web interface at `http://127.0.0.1:8000`:
- **Today:** Top shortlisted jobs matching your profile with fit breakdowns.
- **Jobs:** Search, filter by tech keywords, workplace (remote/hybrid/onsite), and location.
- **Projects:** Write detailed project accounts and extract verified, approved facts. Approved facts feed into cover letters, application answers, summaries and resume bullets. With **Settings > Tailoring** set to *dynamic* they can also appear as new project blocks on a tailored resume, in your template's own style.
- **Tracker:** Kanban board tracking Saved, Applied, Interview, and Offer stages.
- **Resumes:** View base resume templates, extracted facts, and generate tailored 1-page PDFs on demand.
- **Health:** System doctor diagnostics, scheduler status, database size, and API budget ledger.

### Common CLI Commands
Run commands inside your virtual environment (`.venv\Scripts\python.exe -m jobhunt` on Windows, `.venv/bin/python -m jobhunt` on macOS/Linux):
```bash
jobhunt doctor           # Environment, tools, and permissions diagnostic check
jobhunt upgrade          # Safe upgrade: backs up DB, runs migrations, updates packages/web
jobhunt schedule-status  # View installed tasks, next run times, and missed executions
jobhunt golden-snapshot  # Export regression snapshot for integrity verification
```

---

### Gemini key, base resumes and your own facts (v17)
* **Where the Gemini key comes from & how to test it:** Save your key in **Settings > Gemini > Save Key** (stored locally in `.secrets/gemini_api_key`). Precedence is `.secrets/gemini_api_key` > `GEMINI_API_KEY` env var > `.env` > `config.local.yaml` > `config.yaml` (unsafe). Click **Test key** (runs a free read-only `models.list` check and verifies each configured task model) or the optional **Send one tiny test request** (shows the cost estimate first and goes through the budget guard). See `docs/OPERATIONS.md` section 9.
* **Settings > Resumes** lets you view the PDF and `.tex`, compile again, replace a base and download both.
* **Settings > Facts** lets you add, edit (with history), archive and restore facts. Your additions are stored in `data/profile/facts_user.yaml`; the tailoring engine treats them as approved sources.

### Projects (v18a, v18b)
* Write a project in your own words on the **Projects** page; the app proposes facts, checks each against your text (quote, numbers, technologies, claim words) and you approve them. Nothing reaches a resume until you approve it.
* Every approved fact keeps its provenance (`project:<id>`), can have shorter wordings you also approve, and is held back automatically if you later edit the source text (stale) or archive it.

### Dynamic tailoring (v18b)
* **Settings > Tailoring** has a mode: **classic** (the default, exactly the behaviour you know) or **dynamic**. Dynamic is offered only when a base resume has one real project block and one real experience block to copy the style from; Settings lists each base with the reason when it is not ready.
* Dynamic chooses from *every* approved fact and project, not only what the base resume shows. Each fact is scored by how much it adds for this job (matched requirements, family and style, impact, recency, priority, flagship, optional semantic similarity) with diminishing returns and a similarity penalty so one page is not ten versions of the same story. It then fits the page by compiling: shorter approved wording first, then dropping the weakest line, or adding the next best when the page is under-filled.
* **No fabrication:** every bullet is the exact text of an approved fact (or a base bullet). The model never writes resume text; an optional model plan may only *name fact ids*, which are checked and bounded. Skills are reordered, never added. The validator and the one-page check are mandatory; if either fails you get the specific reason, never a silently different resume.
* On **Resumes**, a dynamic version shows every choice with the reason it was made, the score parts, the requirements it covers, near-miss alternatives, page fill and page count. **Lock** / **Exclude** any fact and click **Re-tailor with these choices** (excluded beats locked). **Compare with classic** builds both as throwaway previews (nothing is stored, no R-number used) and shows them side by side.
* Going back is one click: set the mode to classic. Resumes made in either mode stay as they were.
* **New profiles** start in dynamic when the setup wizard is first completed, but only if a base resume supports it (otherwise classic). This follows an offline evaluation gate (`python scripts/eval_v18b.py real|synthetic`, `config.yaml: tailoring.fresh_profile_mode`). An existing profile, a saved choice, or a profile that already has tailored resumes is never switched.

### Evidence gaps (v18b)
* For a dynamic version the page also lists job requirements that **no approved fact supports**. The resume will not claim them. **Add a fact** opens the fact form pre-filled with the term; once you approve a fact for it, the next tailoring can use it. Requirements already listed in your Skills section are marked as such.

## Where Your Data Lives & How to Back It Up

All user data is stored locally:
- Database: `data/jobhunt.sqlite3` (SQLite with Write-Ahead Logging).
- Base Resumes: `data/resumes/`
- Tailored Resumes & PDFs: `data/tailored/`
- Configuration & Overrides: `data/settings.yaml`
- Automatic Database Backups: `data/backups/`

### Upgrading the Repo Safely
A friend or collaborator can update anytime with two commands:
```bash
git pull
jobhunt upgrade
```
`jobhunt upgrade` automatically creates a verified database backup in `data/backups/`, applies new schema migrations, installs updated dependencies if `requirements.lock` changed, and rebuilds the web UI if frontend files changed. It never runs `git pull` on its own.

---

## Troubleshooting

| Problem | Symptoms | Fix |
|---|---|---|
| **Port 8000 in use** | Another local service is using port 8000 | jobhunt automatically binds to the next available free port. Check terminal output for the URL or pass `--port 8080`. |
| **Tectonic missing** | Tailored LaTeX builds without generating PDFs | Run `jobhunt doctor`. Download Tectonic to `tools/tectonic/`, install via package manager (`brew install tectonic` on Mac, `scoop install tectonic` on Windows), or set `TECTONIC_PATH`. |
| **Gemini 402 / Billing error** | API calls fail with HTTP 402 ("prepayment credits depleted") or 403 ("outstanding balance") | Your Google AI account has no prepaid credits or has an unpaid balance. Add credits in Google AI Studio / Cloud billing, or switch to a free-tier API key in **Settings > Gemini**. Note: the app's own monthly USD cap only guards local budget tracking and is completely separate from Google's billing/credits. Local scoring, relevance gating, and classic/dynamic deterministic tailoring still work at $0. |
| **Gemini 429 / Quota limit** | API calls fail with rate limit or daily quota error | Wait a few minutes (or until the daily reset), use a paid/higher-tier key, or lower `budget.daily_calls` in **Settings > Budget**. App falls back to free rule-based matching and deterministic tailoring. |
| **Model not found** | API error citing invalid model name | In Settings -> Gemini, select a model from your API key's live supported model list. |
| **Ollama not running** | Similarity score reports 0 or Ollama unavailable | Start Ollama (`ollama serve`). In Settings -> Embeddings, you can switch provider to `gemini` or `none` (renormalizes fit and location weights automatically). |
| **macOS LaunchAgents error** | `schedule-install` fails on macOS | Ensure your terminal has permission to write to `~/Library/LaunchAgents`. Alternatively, use the default `in_app` backend. |
| **LaTeX PDF font errors** | First compile fails on missing fonts | Tectonic downloads required LaTeX packages on its first compile (requires internet once). Subsequent compiles run 100% offline. |

---

## Frequently Asked Questions (FAQ)

- **How much does it cost?** $0 in Pure Offline Mode or with Ollama embeddings. With Gemini API enabled, standard daily usage costs approximately $0.01 to $0.05 per day under default conservative budget caps.
- **What are the free-tier limits?** Google Gemini provides a free tier with 15 RPM. jobhunt includes a strict rate-limiter and daily budget guard to keep requests well within free limits.
- **How do I reset my setup?** Go to Settings -> Danger Zone -> Move Aside & Reset, or start fresh with `jobhunt --data-dir <new_folder> serve`.
- **How do I delete everything?** Terminate the server and delete the `data/` and `.secrets/` folders. Zero traces remain outside the repo directory.

---

## How the Matching Works (in 10 Lines)

1. Pre-filter excludes non-matching titles, hard knockouts, and unsupported levels.
2. Location classifier resolves country, city, and workplace eligibility against candidate residency.
3. Strict triage evidence verification checks verbatim posting quotes for seniority and citizenship cues.
4. Embedding engine computes vector cosine similarity against candidate profile (Ollama or Gemini).
5. Role family matcher computes keyword and semantic fit across software engineering specializations.
6. Composite formula combines components: `final_score = w_fit * fit + w_sim * similarity + w_loc * location - penalties`.
7. When similarity is disabled (`provider: none`), weights are automatically renormalized: `w_fit` and `w_loc` scale to 1.0.
8. Ranker filters target roles into shortlist; jobs scoring >= 75 surface on the Today feed.
9. Tailor builds customized 1-page LaTeX resume selecting matching bullet points strictly from confirmed facts.
10. Tectonic compiles the tailored LaTeX source inside an isolated sandbox into a publication-ready PDF.

---

## Contributing & Bug Reports

If something looks wrong, run `jobhunt doctor --report` and send the generated `doctor_report.txt` file (it is automatically scrubbed of keys, emails, phone numbers, home paths, and personal resume text). You can also include your OS and architecture and any relevant lines from `data/logs/`.

**Privacy Notice:** Never include personal resumes, application answers, or unmasked credentials in bug reports.
