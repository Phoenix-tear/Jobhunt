# Operations Guide

Operational instructions for running, maintaining, and automating `jobhunt` on Windows, macOS, and Linux.

---

## 1. Starting the Application

Always run within the project virtual environment:
- **Windows (PowerShell):** `.\scripts\start.ps1` (or `.\.venv\Scripts\python.exe -m jobhunt serve`)
- **macOS / Linux (Bash):** `./scripts/start.sh` (or `.venv/bin/python -m jobhunt serve`)

When started, `jobhunt serve`:
1. Creates an automatic backup if pending schema migrations exist, then applies them.
2. Binds strictly to `127.0.0.1:8000` (the start scripts pick the next free port, 8001-8010, if 8000 is occupied and print the real URL).

**Supported versions:** Python >= 3.12 (CI: 3.12 and 3.13), Node.js >= 22.12 (CI: Node 22). `requirements.lock` pins `numpy==2.5.4`, which needs Python 3.12+, and vitest 5 needs Node 22.12+.
3. Serves the prebuilt React web application from `web/dist/` and provides Swagger API docs at `http://127.0.0.1:8000/api/docs`.

### Development Mode (Frontend Live Reload)
For active web UI development with hot module reloading:
1. Terminal 1 (API Server): `python -m jobhunt serve`
2. Terminal 2 (Vite Dev Server): `cd web && npm run dev` (runs on `http://localhost:5173` with API proxying to port 8000)

---

## 2. Upgrading the Installation Safely

To update code without risking data loss or configuration drift:
```bash
git pull
jobhunt upgrade
```

**Order of execution in `jobhunt upgrade`:**
1. **Verified Backup:** Creates a full database backup in `data/backups/jobhunt_pre_upgrade_<timestamp>.sqlite3`.
2. **Database Migrations:** Applies any new SQL migrations additively.
3. **Lockfile Sync:** If `requirements.lock` changed, installs updated Python packages.
4. **Web Build:** If `web/` source code changed, executes `npm ci && npm run build`.
5. `jobhunt upgrade` **never runs `git pull` on its own**, ensuring you retain full control over git branching and checkout state.

### Restarting After an Update
1. Stop the running server window (`Ctrl+C`) so it stops serving old code.
2. Start it again with `.\scripts\start.ps1` on Windows (or `./scripts/start.sh` on macOS/Linux).
3. Open **Health** and confirm the **Running build** commit matches the commit on disk (the stale-code banner disappears).

---

## 3. Modular Scheduler Backends

`jobhunt` provides three modular scheduler backends:

| Backend Name | Operating System | Execution Mechanism | Privileges Required |
| --- | --- | --- | --- |
| `in_app` *(Default)* | Windows / macOS / Linux | Background thread inside `serve` process | Zero (runs in user space) |
| `windows_task_scheduler` | Windows | Windows Task Scheduler (`jobhunt-*` tasks) | Standard User (no admin) |
| `macos_launchd` | macOS | Per-user LaunchAgents (`~/Library/LaunchAgents/`) | Standard User (no sudo) |

### Managing Scheduled Tasks
```bash
# Check scheduler status, last execution times, and missed runs
jobhunt schedule-status

# Install automated daily schedule into active backend (needs --yes)
jobhunt schedule-install --yes

# Cleanly remove all scheduled tasks
jobhunt schedule-remove
```

### Automatic Skipping of Optional Tasks ("Skipped" vs "Missed")
- **Skipped:** An optional task intentionally did not run for a known reason (for example, `ingest-email` when Gmail is not configured or its OAuth token expired). Skipped tasks count as **0 missed runs** and never trigger missed-run or stale-source alerts.
- **Missed:** A required task (such as `ingest`, `match`, `triage`, or `discover`) passed its scheduled window without succeeding. Use **Run missed tasks now** on Health to catch up.

### Why Sleeping Laptops Miss Runs (Recommended Windows Power Settings)
Windows Task Scheduler cannot start a task while a laptop is shut down, hibernating without wake timers, or asleep with the lid closed. On **Windows**, for reliable nightly runs set:
- **Plugged in -> Sleep:** **Never**
- **Plugged in -> When I close the lid:** **Do nothing** (Control Panel -> Power Options -> Choose what closing the lid does)
- Keep **Skip heavy tasks on battery** enabled in **Settings > Schedule** on laptops (the default for new profiles) so multi-hour runs wait for AC power instead of draining the battery.

---

## 4. Daily Morning Check (`jobhunt morning-check`)

The daily morning check provides an automated one-screen health and operational report:
```bash
jobhunt morning-check
```

### Report Contents
1. **Scheduled Tasks Status:** Flags failed runs or missed runs since yesterday.
2. **AI Budget Forecast:** Month-to-date spend, completed 7-day average run rate, projected month total, and cap warnings.
3. **System & Hardware:** Reachability of local Ollama server and available GPU VRAM.
4. **Triage & Queue Coverage:** Count and percentage of visible relevant jobs judged by the local model vs Gemini.
5. **Daily Pipeline Activity:** Number of stale postings auto-hidden today.
6. **Recent Errors:** First line of any error logged in `scheduled_runs` during the last 24 hours.

### Exit Codes & Integration
- **`0`:** Report completed normally (including when "ATTENTION NEEDED" items are listed inside the report text).
- **Non-zero (`1`+):** Reserved for unexpected crashes when generating the report.
- Output is automatically mirrored to `data/morning_check.txt` and surfaced prominently on the web UI **Health** page (including a stale-code warning if the live server is running an older commit than disk).

---

## 5. Gmail Job Alert Ingestion & 7-Day OAuth Expiry

`jobhunt` supports optional read-only ingestion of job alert emails from LinkedIn, Indeed, and Google Alerts via Gmail API (`jobhunt ingest-email`).

### Why Gmail Refresh Tokens Expire in 7 Days
When you create a Google Cloud OAuth Client ID, Google defaults the application publishing status to **"Testing"**. 
> [!IMPORTANT]
> Under Google Cloud's security policies, OAuth refresh tokens for projects in **"Testing"** mode automatically expire after **7 days**.

### Re-Authorizing Gmail
When a token expires, `jobhunt` handles it gracefully:
1. `ingest-email` logs a `skipped: gmail auth expired` status instead of throwing errors or corrupting state.
2. `morning-check` reports `SKIPPED (Gmail token expired)` without breaking core job matching.
3. To refresh your authorization:
   ```bash
   jobhunt gmail-auth
   ```
   This opens your browser to grant read-only access and updates `.secrets/token.json`.
4. *Tip for permanent tokens:* To prevent 7-day token expiration, navigate to your Google Cloud Console -> **OAuth consent screen** and set Publishing Status to **"In Production"** (requires no verification if kept for personal use).

---

## 6. Local Ollama & Hardware Acceleration

jobhunt supports 100% offline vector embeddings and local LLM triage using Ollama:
- **Default Embeddings Model:** `mxbai-embed-large` (1024 dimensions) or `nomic-embed-text`.
- **Default Local Triage Model:** `qwen2.5:7b-instruct` (configured in `config.yaml`).
- **Apple Silicon (macOS):** Metal acceleration is utilized automatically by Ollama. Macs with 8 GB unified memory should keep local LLM triage disabled and use the deterministic relevance gate.
- **Windows / Linux:** NVIDIA GPUs with CUDA are automatically leveraged for fast inference; CPU fallback executes gracefully when no dedicated GPU is detected.

---

## 7. Tectonic LaTeX Engine Sandboxing

Tailored 1-page resumes are compiled using the modern Tectonic LaTeX engine:
- **Executable Discovery:** Checks `tools/tectonic/<os-arch>/`, `tools/tectonic/`, `TECTONIC_PATH`, and system `PATH`.
- **Security Sandboxing:** Tectonic runs with `--untrusted` / `-no-shell-escape`, disallowing system commands or filesystem traversal.
- **Strict Limits:** Output is budgeted to 1 page, with process execution timeouts and PDF size caps.
- **First Compile Cache:** Tectonic automatically pulls needed LaTeX packages on the very first compilation (requires internet once). All subsequent compilations run 100% offline.

---

## 8. Backups and Database Recovery

All application data lives in `data/jobhunt.sqlite3`.

### Automated Backups
- Before any database migration executes, `db.migrate_with_backup` automatically creates a full, verified copy in `data/backups/jobhunt_pre_upgrade_<timestamp>.sqlite3`.

### Manual Backup & Restore
- **Backup:** Stop `jobhunt serve` and copy `data/jobhunt.sqlite3` to your preferred backup location, or use SQLite online backup:
  ```powershell
  sqlite3 data/jobhunt.sqlite3 ".backup 'data/backups/manual_backup.sqlite3'"
  ```
- **Restore:** Terminate `jobhunt serve`, replace `data/jobhunt.sqlite3` with your backup copy, and restart the server.

## 9. Gemini API Key: Where It Lives and Which One Wins

One key can exist in several places. The app uses the first one it finds, in this order (`src/jobhunt/settings/secrets.py`, `resolve_gemini_key`):

1. `.secrets/gemini_api_key` (what **Settings > Gemini > Save Key** writes)
2. the `GEMINI_API_KEY` environment variable
3. `.env`
4. `config.local.yaml`
5. `config.yaml` (not safe: it is committed, so this source is flagged)

The command line, the scheduled tasks and the web server all use the same order. **Settings > Gemini** shows `{present, source, last4}` read back from disk, and a warning if a lower-priority place holds a *different* key (a "shadowed" key). The **Remove the old key from .env** button asks first, writes `.env.bak`, and removes only the `GEMINI_API_KEY` line; nothing touches `.env` otherwise.

**Test the key**: *Test key* calls the read-only `models.list` (no cost) and checks that the model configured for each task exists. *Send one tiny test request* is optional: it shows the cost estimate first and goes through the budget guard. Messages are plain language ("Google says your prepaid credits are used up"), never Python errors.

### "Deterministic path" on a tailored resume & 402 / 429 Errors
The Resumes page and the job panel say *why* no model was used (prepaid credits used up, quota, key rejected, model name not found, timeout, network, unusable plan, over your budget) and offer **Retry**, which shows the cost estimate before anything is sent.
* **HTTP 402 (or 403 billing balance):** Google reports that prepaid credits are depleted or the billing account has an outstanding balance. Add credits in Google AI Studio / Cloud billing, or switch to a free-tier key in **Settings > Gemini**.
* **HTTP 429:** Rate limit (RPM) or daily quota exceeded. Wait a few minutes or until the daily reset, or lower daily call limits in **Settings > Budget**.
* **App cap vs Google billing:** Jobhunt's monthly USD cap in `data/settings.yaml` (**Settings > Budget**) is a local safety limit tracked in `llm_usage`; it is completely separate from Google's own billing account and prepaid credit balance. Health, `jobhunt doctor`, and `morning-check` surface billing errors (`billing error (402) since <date>`) and any 402/429 errors from the last 24 hours.

## 10. Projects, Dynamic Tailoring & Evidence Gaps (v18a / v18b)

* **Projects (`/projects`):** Write detailed project descriptions, click **Suggest facts from this project** (or **Split into candidate sentences** for $0 offline extraction), verify each candidate against its verbatim quote/numbers/tech rules, and approve them into `data/profile/facts_user.yaml` (`source: project:<id>`).
* **Classic vs Dynamic Tailoring (`Settings > Tailoring`):** **Classic** keeps your existing base resume block structure. **Dynamic** scores every approved fact across your resumes and projects, renders new project blocks in your template's exact style (verified by `learn_block_templates` round-trip proof), fits strictly onto 1 page, and never invents text. On **Resumes**, **Lock** / **Exclude** facts and re-tailor, or click **Compare with classic** to inspect throwaway side-by-side previews of both engines.
* **Evidence gaps:** Dynamic versions list job requirements that no approved fact supports, with an **Add a fact** shortcut pre-filled with the missing term (never claimed on the resume until a fact is approved).

## 11. Base Resumes and Facts (Settings)

* **Settings > Resumes**: one card per base resume. View PDF, View .tex (read only, line numbers, copy), download both, *Compile again*, *Replace* (the old file goes to `data/trash/resumes`, never deleted), and *Facts from this resume*.
* **Settings > Facts**: facts parsed from your `.tex` live in `data/profile/facts_tex.md` (unchanged by this feature). Facts you add live in `data/profile/facts_user.yaml` (git-ignored). Edits keep their history; *Archive* hides a fact and *Restore* brings it back; nothing is hard-deleted. Each fact shows its source (`base_tex` or `user_added`) and how many tailored resumes used it.

## 12. Settings Persistence & Diagnostics

Everything on Settings is saved to disk and read back after a refresh or restart: Gemini key (`.secrets`), Budget/Schedule/Sources/Profile/Tailoring preferences (`data/settings.yaml`), application answers (`data/profile/application_answers.yaml`, only the keys you change; comments are kept), summaries, resumes and facts. `scripts/contract_check.py` lists every `/api/...` call the web app makes that has no matching backend route (it should print none). `web/scripts/v17_persistence.cjs` is a one-run browser check in a temporary data folder on a free port.

If something looks wrong, run `jobhunt doctor --report` (`.venv\Scripts\python.exe -m jobhunt doctor --report` on Windows, `.venv/bin/python -m jobhunt doctor --report` on macOS/Linux) and send the generated `doctor_report.txt` file written at the repo root (all keys, emails, phone numbers, home paths, and resume contents are scrubbed automatically).

## 13. Setup Internals & Defaults Reference

* **Setup scripts (`scripts/setup.ps1`, `scripts/setup.sh`):** Create `.venv`, install `requirements.lock`, check Node >= 22.12, build `web/dist/` (`npm ci && npm run build`), download Tectonic into `tools/tectonic/`, create `data/` and `.secrets/`, and run `jobhunt doctor`. On macOS/Linux, run `chmod +x ./scripts/*.sh` before executing `./scripts/setup.sh` or `./scripts/start.sh` (scripts are tracked as `0644`). Neither script installs Ollama, pulls Ollama models, or starts a server.
* **Resume upload validation (`src/jobhunt/resumes/validator.py`):** Accepts plain-text LaTeX `.tex` files only (max **2 MB**). The wizard file picker filters to `.tex` and refuses other extensions (`"Only .tex LaTeX files are supported"`). The API rejects non-`.tex` extensions, binary files such as PDF or `.docx` (null-byte sniffing), and text without LaTeX commands (`\documentclass`, `\section`, etc.).
* **Ollama models & offline fallback:** Setup does not pull any models automatically (and `schedule/runner.py` explicitly skips auto-pulling). `config.yaml` defaults to `embedding.provider: gemini`, `embedding.local_model: nomic-embed-text` (768-dim), and `local_llm.enabled: false` (`triage.local_llm_model: qwen2.5:7b-instruct`). `config.local.example.yaml` selects `embedding.provider: local` with `mxbai-embed-large` (1024-dim); if using that config, pull the model yourself via `ollama pull mxbai-embed-large` (or switch `provider` to `gemini` or `none`). When Ollama is offline, the wizard marks it `"Ollama: Offline (Gracefully Skipped)"` and first ingest skips local similarity.
* **Budget caps & presets:** The setup wizard defaults to **Free Tier Only** (`$1.00/month`, `20` daily pipeline calls, `15` interactive clicks/day), and also offers **Paid Starter** (`$5.00/month`, `60` / `40`) and **Custom**. Raw `config.yaml` before wizard overrides uses `monthly_usd: 10.0` (`daily_calls: 200`, `interactive_daily_calls: 40`); `config.local.example.yaml` uses `monthly_usd: 5.0` (`daily_calls: 60`).
* **Tester feedback template & demo mode:** Run `jobhunt feedback-template` to print the 10-question tester questionnaire. For trying the app with synthetic data (`Alex Chen`), the Welcome screen in `/setup` also offers an isolated demo workspace under `data/demo/`.
* **First ingest vs full scheduled ingest:** The wizard's **Run Quick First Ingest** is time-capped at **15 minutes** (`setup.first_ingest_time_cap_minutes`) and fetches fast sources first. A full scheduled `ingest` across all 2,500+ company boards can take an hour or more.
