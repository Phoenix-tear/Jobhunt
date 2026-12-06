// v17: one browser run of Settings persistence in a throw-away data dir on a free port (never 8000, never your real data).
// Adds a fact in the UI, hard-refreshes, restarts the server, and checks the fact is still there; also opens the Resumes
// and Gemini tabs. Prints console errors and failed requests. Does not save any API key.
const { chromium } = require('playwright')
const { spawn } = require('node:child_process')
const path = require('node:path')
const os = require('node:os')
const http = require('node:http')
const net = require('node:net')

const ROOT = path.resolve(__dirname, '../..')
const DATA = path.join(os.tmpdir(), `jobhunt_v17_${Date.now()}`)
const FACT = 'Cut nightly report time from 40 seconds to 6 seconds with a cached query layer'

const freePort = () =>
  new Promise((resolve) => {
    const s = net.createServer()
    s.listen(0, '127.0.0.1', () => {
      const { port } = s.address()
      s.close(() => resolve(port))
    })
  })

const get = (url) =>
  new Promise((resolve, reject) => {
    http.get(url, (res) => {
      let body = ''
      res.on('data', (c) => (body += c))
      res.on('end', () => resolve({ status: res.statusCode, body }))
    }).on('error', reject)
  })

async function waitFor(url, ms = 30000) {
  const t = Date.now()
  while (Date.now() - t < ms) {
    try {
      const r = await get(url)
      if (r.status < 500) return
    } catch {}
    await new Promise((r) => setTimeout(r, 300))
  }
  throw new Error(`server not ready: ${url}`)
}

const start = (port) =>
  spawn(path.join(ROOT, '.venv/Scripts/python.exe'), ['-m', 'jobhunt', 'serve', '--port', String(port), '--data-dir', DATA], {
    cwd: ROOT,
    stdio: 'ignore',
  })

async function enterDemo(base) {
  const boot = JSON.parse((await get(`${base}/api/bootstrap`)).body)
  const token = boot.token || boot.csrf_token
  await new Promise((resolve, reject) => {
    const req = http.request(`${base}/api/setup/demo/enter`, { method: 'POST', headers: { 'X-Jobhunt-Token': token, Origin: base, 'Content-Length': 0 } }, (r) => {
      r.resume()
      r.on('end', resolve)
    })
    req.on('error', reject)
    req.end()
  })
}

async function main() {
  const port = await freePort()
  if (port === 8000) throw new Error('refusing port 8000')
  const base = `http://127.0.0.1:${port}`
  const problems = []
  const results = []
  let server = start(port)
  const browser = await chromium.launch({ channel: 'chrome', headless: true })
  try {
    await waitFor(`${base}/api/setup/state`)
    await enterDemo(base) // demo mode keeps its files under <data>/demo, so they survive a restart; it only has to be re-entered
    const page = await browser.newPage()
    page.on('console', (m) => m.type() === 'error' && problems.push(`console: ${m.text()}`))
    page.on('requestfailed', (r) => problems.push(`failed request: ${r.method()} ${r.url()}`))
    page.on('response', (r) => r.status() >= 400 && problems.push(`HTTP ${r.status()}: ${r.request().method()} ${r.url().replace(base, '')}`))

    await page.goto(`${base}/settings?tab=facts`)
    await page.getByRole('button', { name: 'Add fact', exact: true }).first().click()
    await page.locator('#fact-text').fill(FACT)
    await page.locator('form[aria-label="Add a fact"] button[type=submit]').click({ timeout: 8000 }).catch(() => {}) // the form closes as soon as the save succeeds
    await page.getByText('Fact added').waitFor({ timeout: 10000 })
    results.push(['fact added in the UI', true])

    await page.reload({ waitUntil: 'networkidle' })
    results.push(['fact still listed after a hard refresh', await page.getByText(FACT).count() > 0])

    server.kill()
    await new Promise((r) => setTimeout(r, 1500))
    server = start(port)
    await waitFor(`${base}/api/setup/state`)
    await enterDemo(base)
    await page.goto(`${base}/settings?tab=facts`, { waitUntil: 'networkidle' })
    results.push(['fact still listed after a server restart', await page.getByText(FACT).count() > 0])

    await page.goto(`${base}/settings?tab=resumes`, { waitUntil: 'networkidle' })
    results.push(['Resumes tab opens', (await page.locator('body').innerText()).length > 0 && (await page.getByText(/base resume/i).count()) > 0])
    await page.goto(`${base}/settings?tab=gemini`, { waitUntil: 'networkidle' })
    results.push(['Gemini tab shows key status', await page.getByText(/Present|Not configured/).count() > 0])
  } finally {
    await browser.close()
    server.kill()
  }
  console.log(JSON.stringify({ port, data_dir_is_temp: DATA.startsWith(os.tmpdir()), results, problems }, null, 2))
  process.exit(results.every(([, ok]) => ok) ? 0 : 1)
}

main().catch((e) => {
  console.error(e)
  process.exit(2)
})
