const { chromium } = require('playwright')
const { spawn } = require('node:child_process')
const path = require('node:path')
const os = require('node:os')
const http = require('node:http')

const PORT = 8093
const BASE_URL = `http://127.0.0.1:${PORT}`
const OUT_DIR = path.resolve(__dirname, '../../data/eval/v16_screens')
const TEMP_DATA_DIR = path.join(os.tmpdir(), `jobhunt_v16_dialogs_${Date.now()}`)

const VIEWPORTS = [
  { name: 'desktop', width: 1440, height: 900 },
  { name: 'mobile', width: 390, height: 844 },
]

const THEMES = ['light', 'dark']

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

async function getCsrfToken() {
  return new Promise((resolve, reject) => {
    http
      .get(`${BASE_URL}/api/bootstrap`, (res) => {
        let data = ''
        res.on('data', (chunk) => (data += chunk))
        res.on('end', () => {
          try {
            const parsed = JSON.parse(data)
            resolve(parsed.token || parsed.csrf_token || '')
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
  const pythonExe = path.resolve(__dirname, '../../.venv/Scripts/python.exe')
  const serverProc = spawn(
    pythonExe,
    ['-m', 'jobhunt', 'serve', '--port', String(PORT), '--data-dir', TEMP_DATA_DIR],
    {
      stdio: ['ignore', 'pipe', 'pipe'],
      cwd: path.resolve(__dirname, '../..'),
    }
  )

  try {
    await waitForServer(`${BASE_URL}/api/setup/state`)
    await postJson('/api/setup/demo/enter')

    const browser = await chromium.launch({
      channel: 'chrome',
      headless: true,
    })

    for (const vp of VIEWPORTS) {
      for (const theme of THEMES) {
        const page = await browser.newPage({ viewport: { width: vp.width, height: vp.height } })
        await page.goto(`${BASE_URL}/jobs`)
        await page.waitForSelector('main')

        await page.evaluate((th) => {
          localStorage.setItem('jobhunt-theme', th)
          if (th === 'dark') {
            document.documentElement.classList.add('dark')
          } else {
            document.documentElement.classList.remove('dark')
          }
        }, theme)
        await page.waitForTimeout(300)

        // Select first job
        await page.keyboard.press('j')
        await page.waitForTimeout(200)

        // Open "Not applying" dialog
        await page.keyboard.press('x')
        await page.waitForTimeout(300)
        await page.screenshot({ path: path.join(OUT_DIR, `dialog_not_applying__${theme}__${vp.name}.png`) })
        console.log(`  ✓ Captured dialog_not_applying__${theme}__${vp.name}.png`)
        await page.keyboard.press('Escape')
        await page.waitForTimeout(200)

        // Open "Applied" dialog
        await page.keyboard.press('a')
        await page.waitForTimeout(300)
        await page.screenshot({ path: path.join(OUT_DIR, `dialog_applied__${theme}__${vp.name}.png`) })
        console.log(`  ✓ Captured dialog_applied__${theme}__${vp.name}.png`)
        await page.keyboard.press('Escape')

        await page.close()
      }
    }

    await browser.close()
  } finally {
    serverProc.kill('SIGINT')
    serverProc.kill('SIGTERM')
  }
}

run().catch((err) => {
  console.error(err)
  process.exit(1)
})

