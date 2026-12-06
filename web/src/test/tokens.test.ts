import { describe, expect, it } from 'vitest'
import { DECLARED_CONTRAST_PAIRS, darkTokens, getContrastRatio, lightTokens } from '../lib/tokens'
import * as fs from 'node:fs'
import * as path from 'node:path'

describe('WCAG AA Token Contrast Compliance', () => {
  it('all declared pairs in light theme reach or exceed WCAG AA thresholds', () => {
    const failures: string[] = []
    for (const pair of DECLARED_CONTRAST_PAIRS) {
      const fg = lightTokens[pair.fgKey]
      const bg = lightTokens[pair.bgKey]
      const ratio = getContrastRatio(fg, bg)
      if (ratio < pair.minRatio) {
        failures.push(
          `Light theme: ${pair.name} (${pair.fgKey}: ${fg} on ${pair.bgKey}: ${bg}) ratio is ${ratio.toFixed(2)}:1, required >= ${pair.minRatio}:1`
        )
      }
      expect(ratio).toBeGreaterThanOrEqual(pair.minRatio)
    }
    expect(failures).toEqual([])
  })

  it('all declared pairs in dark theme reach or exceed WCAG AA thresholds', () => {
    const failures: string[] = []
    for (const pair of DECLARED_CONTRAST_PAIRS) {
      const fg = darkTokens[pair.fgKey]
      const bg = darkTokens[pair.bgKey]
      const ratio = getContrastRatio(fg, bg)
      if (ratio < pair.minRatio) {
        failures.push(
          `Dark theme: ${pair.name} (${pair.fgKey}: ${fg} on ${pair.bgKey}: ${bg}) ratio is ${ratio.toFixed(2)}:1, required >= ${pair.minRatio}:1`
        )
      }
      expect(ratio).toBeGreaterThanOrEqual(pair.minRatio)
    }
    expect(failures).toEqual([])
  })

  it('selected chip styling meets WCAG AA in both themes', () => {
    const lightRatio = getContrastRatio(lightTokens.onAccentSoft, lightTokens.accentSoft)
    const darkRatio = getContrastRatio(darkTokens.onAccentSoft, darkTokens.accentSoft)

    expect(lightRatio).toBeGreaterThanOrEqual(4.5)
    expect(darkRatio).toBeGreaterThanOrEqual(4.5)
  })
})

describe('Token Table Completeness', () => {
  it('light and dark tokens have identical keys and valid 6-character hex values', () => {
    const lightKeys = Object.keys(lightTokens).sort()
    const darkKeys = Object.keys(darkTokens).sort()
    expect(lightKeys).toEqual(darkKeys)

    const hexRegex = /^#[0-9a-fA-F]{6}$/
    for (const [key, val] of Object.entries(lightTokens)) {
      expect(val, `light token ${key} is valid hex`).toMatch(hexRegex)
    }
    for (const [key, val] of Object.entries(darkTokens)) {
      expect(val, `dark token ${key} is valid hex`).toMatch(hexRegex)
    }
  })
})

describe('Raw Color Class & Hex Value Scanner', () => {
  const RAW_COLOR_PATTERN = /\b(bg|text|border|ring|fill|stroke)-(stone|slate|gray|zinc|neutral|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose|brand)-[0-9]+\b/
  const RAW_HEX_PATTERN = /#[0-9a-fA-F]{3,8}\b/

  // Allowlist for any unavoidable third-party styles or token definition files
  const ALLOWLISTED_FILES = new Set([
    'tokens.ts',
    'tokens.test.ts',
    'index.css',
  ])

  function scanDirectory(dir: string, fileList: string[] = []): string[] {
    const entries = fs.readdirSync(dir, { withFileTypes: true })
    for (const entry of entries) {
      const fullPath = path.join(dir, entry.name)
      if (entry.isDirectory()) {
        scanDirectory(fullPath, fileList)
      } else if (entry.isFile() && (entry.name.endsWith('.tsx') || entry.name.endsWith('.ts'))) {
        if (!ALLOWLISTED_FILES.has(entry.name)) {
          fileList.push(fullPath)
        }
      }
    }
    return fileList
  }

  it('no component or page uses raw tailwind color classes or raw hex values', () => {
    const rootSrc = path.resolve(__dirname, '..')
    const filesToScan = scanDirectory(rootSrc)

    const violations: { file: string; line: number; match: string }[] = []

    for (const file of filesToScan) {
      const content = fs.readFileSync(file, 'utf-8')
      const lines = content.split('\n')
      lines.forEach((lineText, idx) => {
        // Skip comment lines in ts/tsx
        const trimmed = lineText.trim()
        if (trimmed.startsWith('//') || trimmed.startsWith('/*') || trimmed.startsWith('*')) {
          return
        }

        const classMatch = lineText.match(RAW_COLOR_PATTERN)
        if (classMatch) {
          violations.push({
            file: path.relative(rootSrc, file),
            line: idx + 1,
            match: `Raw Tailwind color class '${classMatch[0]}'`,
          })
        }

        const hexMatch = lineText.match(RAW_HEX_PATTERN)
        if (hexMatch) {
          violations.push({
            file: path.relative(rootSrc, file),
            line: idx + 1,
            match: `Raw hex color '${hexMatch[0]}'`,
          })
        }
      })
    }

    if (violations.length > 0) {
      const msg = violations.map((v) => `  ${v.file}:${v.line} -> ${v.match}`).join('\n')
      expect.fail(`Found ${violations.length} raw color / hex violations in components or pages:\n${msg}`)
    }

    expect(violations).toHaveLength(0)
  })
})
