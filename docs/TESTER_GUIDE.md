# Getting started with jobhunt

jobhunt finds jobs for you, ranks them, and helps you apply: it tailors your resume to each job and drafts cover letters and answers. It runs on your own computer, and your data stays there. The only thing that costs money is the AI (Google Gemini). A cover letter costs about 3 cents, and you set a monthly limit.

## What you need

- A Windows or Mac laptop that stays plugged in while it works
- Python 3.12 or newer, Node 22.12 or newer, and Git
- A free Gemini key: sign in at https://aistudio.google.com/, click "Get API key", copy it
- Your resume as a LaTeX `.tex` file (up to 2 MB). PDF and Word files are rejected, so export or convert your resume to `.tex` first if needed.
- Ollama (optional, free, https://ollama.com): runs a small AI on your computer so the paid AI is used less. Setup does not install Ollama or download any models; without it, the app skips local matching and still works.

## Install (once)

1. Download the code: `git clone https://github.com/Phoenix-tear/Jobhunt.git`, then open the new `Jobhunt` folder in a terminal.
2. Run the setup script:
   - **Windows (PowerShell):** `.\scripts\setup.ps1`
   - **Mac (Terminal):** `chmod +x ./scripts/*.sh && ./scripts/setup.sh`
3. Start the app:
   - **Windows (PowerShell):** `.\scripts\start.ps1`
   - **Mac (Terminal):** `./scripts/start.sh`
4. Open the address the terminal prints (usually `http://127.0.0.1:8000`; if that port is busy, it picks the next free one from `8001` to `8010`).

## First-time setup (about 10 minutes)

The app opens a setup wizard. Click **Set Up My Own Job Hunt**, then follow the steps in order:

1. **Gemini Key**: paste your Gemini key (it tests the key for you, free)
2. **Budget**: your monthly AI limit (defaults to **Free Tier Only: $1.00/month**; **Paid Starter** is **$5.00/month**, or choose **Custom**)
3. **Resumes**: upload your `.tex` resume (checked on your computer and turned into a list of facts)
4. **Facts Review**: check and tick only the extracted facts that are true
5. **Target Profile**: the roles you want (for example "software engineer", "ML engineer") and your location
6. **Job Sources**: which job sources to use (the defaults are fine)
7. **Schedule**: your timezone (detected for you) and daily run times
8. **Gmail (Optional)**: sign in once for email alerts, or skip it
9. **Ready to Hunt**: click **Run Quick First Ingest** to build your first job list (capped at 15 minutes; the first postings appear quickly). A full background run across all company boards later can take an hour or more, so leave the laptop plugged in.

## Using it every day

1. **Today**: your best-matching jobs. Open one to see why it matches.
2. **Tailor resume**: makes a one-page version of your resume for that job. Check it before you use it. It only uses facts you have approved.
3. **Cover letter and answers**: click write, then read and edit. Never send one you haven't read.
4. **Apply** on the company's own site, then mark the job as applied. The **Tracker** keeps your list.

## Add your projects (this makes your resumes better)

Go to **Projects**, click **+ Add Project**, and write a detailed description of one project: what it does, what you built, the tools, and real numbers. Click **Suggest facts from this project**. Approve only the sentences that are true. Approved facts are what resumes, letters and answers are built from. If a suggestion is rejected, the reason is shown, and it is usually because a number or tool isn't in your description.

## If something looks wrong

- Open **Health**. It says in plain words what is wrong.
- Restart the app after any update: press `Ctrl+C` in the terminal, then run the start command again.
- Gmail alerts need a one-time sign-in; skip it if you don't want email alerts.
- Still stuck? Run this from the `Jobhunt` folder and send `doctor_report.txt` (saved in that folder, with no passwords, keys, emails, or resume text) to whoever gave you this app:
  - **Windows (PowerShell):** `.\.venv\Scripts\python.exe -m jobhunt doctor --report`
  - **Mac (Terminal):** `.venv/bin/python -m jobhunt doctor --report`

## Keeping it up to date

Pull the latest code, run the update helper (which backs up your data first), and restart the app:

- **Windows (PowerShell):** `git pull`, then `.\.venv\Scripts\python.exe -m jobhunt upgrade`, then `.\scripts\start.ps1`
- **Mac (Terminal):** `git pull`, then `.venv/bin/python -m jobhunt upgrade`, then `./scripts/start.sh`
