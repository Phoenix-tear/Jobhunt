const { chromium } = require('playwright')
const { spawn } = require('node:child_process')
const fs = require('node:fs')
const path = require('node:path')
const os = require('node:os')
const http = require('node:http')

const PORT = 8092
const BASE_URL = `http://127.0.0.1:${PORT}`
const OUT_DIR = path.resolve(__dirname, '../../data/eval/v16_screens')
const TEMP_DATA_DIR = path.join(os.tmpdir(), `jobhunt_v16_screens_${Date.now()}`)

const VIEWPORTS = [
  { name: 'desktop', width: 1440, height: 900 },
  { name: 'mobile', width: 390, height: 844 },
]

const THEMES = ['light', 'dark']

const WIZARD_STEPS = [
  'welcome',
  'gemini',
  'budget',
  'resumes',
  'facts',
  'profile',
  'sources',
  'schedule',
  'gmail',
  'finish',
]

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

function waitForServer(url, timeoutMs = 25000) {
  const start = Date.now()
  return new Promise((resolve, reject) => {
    function tryConnect() {
      http
        .get(url, (res) => {
          if (res.statusCode && res.statusCode < 500) {
            resolve(true)
          } else {
            retry()
          }
        })
        .on('error', () => {
          retry()
        })
    }

    function retry() {
      if (Date.now() - start > timeoutMs) {
        reject(new Error(`Server at ${url} did not become ready within ${timeoutMs}ms`))
      } else {
        setTimeout(tryConnect, 300)
      }
    }

    tryConnect()
  })
}

let csrfToken = null

async function getCsrfToken() {
  if (csrfToken) return csrfToken
  return new Promise((resolve, reject) => {
    http
      .get(`${BASE_URL}/api/bootstrap`, (res) => {
        let data = ''
        res.on('data', (chunk) => (data += chunk))
        res.on('end', () => {
          try {
            const parsed = JSON.parse(data)
            csrfToken = parsed.token || parsed.csrf_token || ''
            resolve(csrfToken)
          } catch {
            resolve('')
          }
        })
      })
      .on('error', reject)
  })
}

async function postJson(endpoint, data = {}) {
  const token = await getCsrfToken()
  const body = JSON.stringify(data)
  return new Promise((resolve, reject) => {
    const req = http.request(
      `${BASE_URL}${endpoint}`,
      {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Content-Length': Buffer.byteLength(body),
          'X-Jobhunt-Token': token,
          'Origin': BASE_URL,
        },
      },
      (res) => {
        let responseData = ''
        res.on('data', (chunk) => (responseData += chunk))
        res.on('end', () => {
          try {
            resolve(JSON.parse(responseData || '{}'))
          } catch {
            resolve(responseData)
          }
        })
      }
    )
    req.on('error', reject)
    req.write(body)
    req.end()
  })
}

async function run() {
  console.log(`[Screen Capture] Setting up temporary data dir at: ${TEMP_DATA_DIR}`)
  fs.mkdirSync(TEMP_DATA_DIR, { recursive: true })
  fs.mkdirSync(OUT_DIR, { recursive: true })

  // Write a fixture throwaway resume into temp dir
  const resumeDir = path.join(TEMP_DATA_DIR, 'resumes')
  fs.mkdirSync(resumeDir, { recursive: true })
  const fixtureResume = `\\documentclass{article}
\\begin{document}
\\section*{Alex Chen - Staff Software Engineer}
Experienced systems and platform engineer building high-scale distributed backends.
\\end{document}`
  fs.writeFileSync(path.join(resumeDir, 'resume_fixture.tex'), fixtureResume, 'utf-8')

  const pythonExe = path.resolve(__dirname, '../../.venv/Scripts/python.exe')
  console.log(`[Screen Capture] Starting jobhunt server on port ${PORT}...`)

  const serverProc = spawn(
    pythonExe,
    ['-m', 'jobhunt', 'serve', '--port', String(PORT), '--data-dir', TEMP_DATA_DIR],
    {
      stdio: ['ignore', 'pipe', 'pipe'],
      cwd: path.resolve(__dirname, '../..'),
    }
  )

  serverProc.stdout.on('data', (d) => process.stdout.write(`[Server] ${d}`))
  serverProc.stderr.on('data', (d) => process.stderr.write(`[Server ERR] ${d}`))

  try {
    await waitForServer(`${BASE_URL}/api/setup/state`)
    console.log('[Screen Capture] Server is ready.')

    const browser = await chromium.launch({
      channel: 'chrome',
      headless: true,
    })

    const screenshots = []

    async function captureScreen(page, name, theme, vp) {
      await page.evaluate((th) => {
        localStorage.setItem('jobhunt-theme', th)
        if (th === 'dark') {
          document.documentElement.classList.add('dark')
        } else {
          document.documentElement.classList.remove('dark')
        }
      }, theme)

      await page.waitForTimeout(300)
      const filename = `${name}__${theme}__${vp.name}.png`
      const filepath = path.join(OUT_DIR, filename)
      await page.screenshot({ path: filepath, fullPage: false })
      screenshots.push(filename)
      console.log(`  ✓ Captured ${filename}`)
    }

    // 1. CAPTURE ALL 10 SETUP WIZARD STEPS
    console.log('[Screen Capture] Capturing Setup Wizard steps...')
    for (const stepName of WIZARD_STEPS) {
      await postJson('/api/setup/step', { step: stepName })
      for (const vp of VIEWPORTS) {
        for (const theme of THEMES) {
          const page = await browser.newPage({ viewport: { width: vp.width, height: vp.height } })
          await page.goto(`${BASE_URL}/setup`)
          await page.waitForSelector('h1, h2')
          await captureScreen(page, `wizard_${stepName}`, theme, vp)
          await page.close()
        }
      }
    }

    // 2. ENTER DEMO MODE (Alex Chen)
    console.log('[Screen Capture] Entering demo mode with Alex Chen workspace...')
    const enterRes = await postJson('/api/setup/demo/enter')
    console.log('[Screen Capture] Demo mode entered:', enterRes)
    await sleep(1000)

    // 3. CAPTURE ALL APP ROUTES AND DIALOGS IN DEMO MODE
    console.log('[Screen Capture] Capturing full application views in demo mode...')
    for (const vp of VIEWPORTS) {
      for (const theme of THEMES) {
        const page = await browser.newPage({ viewport: { width: vp.width, height: vp.height } })

        // Today Page
        await page.goto(`${BASE_URL}/today`)
        await page.waitForSelector('main')
        await captureScreen(page, 'today_page', theme, vp)

        // Today Keyboard Shortcuts modal
        await page.keyboard.press('?')
        try {
          await page.waitForSelector('[role="dialog"]', { timeout: 2000 })
          await captureScreen(page, 'today_shortcuts_dialog', theme, vp)
          await page.keyboard.press('Escape')
          await page.waitForTimeout(200)
        } catch {
          console.warn('  ! today shortcuts dialog did not appear')
        }

        // Jobs Page: list
        await page.goto(`${BASE_URL}/jobs`)
        await page.waitForSelector('main')
        await captureScreen(page, 'jobs_page_list', theme, vp)

        // Jobs Page: Drawer open (click first job row or show details)
        const jobRow = page.locator('article, div[class*="cursor-pointer"]').first()
        if (await jobRow.count() > 0) {
          await jobRow.click()
          await page.waitForTimeout(400)
          await captureScreen(page, 'jobs_page_drawer', theme, vp)

          // Decision Dialog: Not applying (press x)
          await page.keyboard.press('x')
          try {
            await page.waitForSelector('[role="dialog"]', { timeout: 2000 })
            await captureScreen(page, 'dialog_not_applying', theme, vp)
            await page.keyboard.press('Escape')
            await page.waitForTimeout(200)
          } catch {
            console.warn('  ! not applying dialog did not appear')
          }

          // Decision Dialog: Applied (press a)
          await page.keyboard.press('a')
          try {
            await page.waitForSelector('[role="dialog"]', { timeout: 2000 })
            await captureScreen(page, 'dialog_applied', theme, vp)
            await page.keyboard.press('Escape')
            await page.waitForTimeout(200)
          } catch {
            console.warn('  ! applied dialog did not appear')
          }
        }

        // Jobs Page: Auto-hidden view
        await page.goto(`${BASE_URL}/jobs?view=auto_hidden`)
        await page.waitForSelector('main')
        await captureScreen(page, 'jobs_page_autohidden', theme, vp)

        // Jobs Page: Empty Search State
        await page.goto(`${BASE_URL}/jobs?q=nonexistentqueryxyz987`)
        await page.waitForSelector('main')
        await captureScreen(page, 'jobs_page_empty_state', theme, vp)

        // Resumes Page
        await page.goto(`${BASE_URL}/resumes`)
        await page.waitForSelector('main')
        await captureScreen(page, 'resumes_page', theme, vp)

        // Tracker Page
        await page.goto(`${BASE_URL}/tracker`)
        await page.waitForSelector('main')
        await captureScreen(page, 'tracker_page', theme, vp)

        // Tracker Page: Add Job Form (expand details)
        const addSummary = page.locator('summary:has-text("Add a job by URL")')
        if (await addSummary.count() > 0) {
          await addSummary.click()
          await page.waitForTimeout(300)
          await captureScreen(page, 'tracker_add_job_form', theme, vp)
        }

        // Health Page
        await page.goto(`${BASE_URL}/health`)
        await page.waitForSelector('main')
        await captureScreen(page, 'health_page', theme, vp)

        // Settings Tabs
        const settingsTabs = [
          'gemini',
          'budget',
          'profile',
          'resumes',
          'facts',
          'summaries',
          'sources',
          'schedule',
          'gmail',
          'danger',
        ]

        for (const tab of settingsTabs) {
          await page.goto(`${BASE_URL}/settings?tab=${tab}`)
          await page.waitForSelector('main')
          await captureScreen(page, `settings_tab_${tab}`, theme, vp)
        }

        // Triage Audit Page
        await page.goto(`${BASE_URL}/audit`)
        await page.waitForSelector('main')
        await captureScreen(page, 'triage_audit_page', theme, vp)

        // Triage Audit Shortcuts Dialog
        await page.keyboard.press('?')
        try {
          await page.waitForSelector('[role="dialog"]', { timeout: 2000 })
          await captureScreen(page, 'triage_audit_shortcuts_dialog', theme, vp)
          await page.keyboard.press('Escape')
          await page.waitForTimeout(200)
        } catch {
          console.warn('  ! audit shortcuts dialog did not appear')
        }

        await page.close()
      }
    }

    await browser.close()
    console.log(`[Screen Capture] Successfully captured ${screenshots.length} screenshots.`)
    console.log(`[Screen Capture] Files saved to: ${OUT_DIR}`)
  } finally {
    console.log('[Screen Capture] Terminating test server...')
    serverProc.kill('SIGINT')
    serverProc.kill('SIGTERM')
  }
}

run().catch((err) => {
  console.error('[Screen Capture] Error:', err)
  process.exit(1)
})
