/**
 * Semantic Design Tokens for jobhunt.
 *
 * Every foreground/background pair declared here is tested against WCAG 2.1 AA:
 * - Normal text: >= 4.5:1
 * - Large text & UI components / borders: >= 3.0:1
 */

export interface ThemeColors {
  // Canvas & Surfaces
  background: string
  surface: string
  surfaceRaised: string
  surfaceHover: string

  // Borders
  border: string
  borderSubtle: string
  borderStrong: string

  // Typography
  text: string
  textMuted: string

  // Brand / Accent
  accent: string
  accentHover: string
  accentSoft: string
  onAccent: string
  onAccentSoft: string

  // Feedback: Success
  success: string
  successSoft: string
  onSuccess: string
  onSuccessSoft: string

  // Feedback: Warning
  warning: string
  warningSoft: string
  onWarning: string
  onWarningSoft: string

  // Feedback: Danger
  danger: string
  dangerSoft: string
  onDanger: string
  onDangerSoft: string

  // Feedback: Info
  info: string
  infoSoft: string
  onInfo: string
  onInfoSoft: string

  // Focus ring
  focusRing: string
}

export const lightTokens: ThemeColors = {
  background: '#fafaf9', // stone-50
  surface: '#ffffff', // white
  surfaceRaised: '#f5f5f4', // stone-100
  surfaceHover: '#f0eeed',

  border: '#94908d', // UI border >= 3.0:1 against surface & background
  borderSubtle: '#e7e5e4', // stone-200 for purely decorative internal dividers
  borderStrong: '#78716c',

  text: '#1c1917', // stone-900 (17.5:1 on white)
  textMuted: '#57534e', // stone-600 (7.6:1 on white)

  accent: '#0f766e', // teal-700 (5.5:1 on white text)
  accentHover: '#115e59', // teal-800
  accentSoft: '#e6fffa', // light teal tint
  onAccent: '#ffffff', // white text on solid accent (5.5:1)
  onAccentSoft: '#0f766e', // teal-700 text on accent-soft (5.2:1)

  success: '#15803d', // green-700 (5.0:1 on white)
  successSoft: '#dcfce7', // green-100
  onSuccess: '#ffffff',
  onSuccessSoft: '#14532d', // green-900 on green-100 (8.3:1)

  warning: '#b45309', // amber-700 (5.0:1 on white)
  warningSoft: '#fef3c7', // amber-100
  onWarning: '#ffffff',
  onWarningSoft: '#78350f', // amber-900 on amber-100 (8.2:1)

  danger: '#b91c1c', // red-700 (6.5:1 on white)
  dangerSoft: '#fee2e2', // red-100
  onDanger: '#ffffff',
  onDangerSoft: '#7f1d1d', // red-900 on red-100 (8.2:1)

  info: '#0369a1', // sky-700 (5.9:1 on white)
  infoSoft: '#e0f2fe', // sky-100
  onInfo: '#ffffff',
  onInfoSoft: '#0c4a6e', // sky-900 on sky-100 (8.2:1)

  focusRing: '#0f766e',
}

export const darkTokens: ThemeColors = {
  background: '#0c0a09', // stone-950
  surface: '#1c1917', // stone-900
  surfaceRaised: '#292524', // stone-800
  surfaceHover: '#322e2b',

  border: '#78716c', // UI border >= 3.6:1 against surface & background
  borderSubtle: '#292524',
  borderStrong: '#a8a29e',

  text: '#f5f5f4', // stone-100 (16.0:1 on surface, 18.1:1 on bg)
  textMuted: '#a8a29e', // stone-400 (6.9:1 on surface, 7.8:1 on bg)

  accent: '#14b8a6', // teal-500
  accentHover: '#2dd4bf', // teal-400
  accentSoft: '#042f2e', // teal-950
  onAccent: '#042f2e', // dark teal on bright teal-500 (5.8:1)
  onAccentSoft: '#5eead4', // teal-300 text on dark teal-950 (9.8:1)

  success: '#22c55e', // green-500
  successSoft: '#052e16', // green-950
  onSuccess: '#052e16', // dark green on green-500 (6.5:1)
  onSuccessSoft: '#86efac', // green-300 on green-950 (10.6:1)

  warning: '#f59e0b', // amber-500
  warningSoft: '#451a03', // amber-950
  onWarning: '#451a03', // dark amber on amber-500 (7.0:1)
  onWarningSoft: '#fde68a', // amber-200 on amber-950 (12.0:1)

  danger: '#dc2626', // red-600 (4.8:1 on white text)
  dangerSoft: '#450a0a', // red-950
  onDanger: '#ffffff',
  onDangerSoft: '#fca5a5', // red-300 on red-950 (8.5:1)

  info: '#38bdf8', // sky-400
  infoSoft: '#082f49', // sky-950
  onInfo: '#082f49', // dark sky on sky-400 (6.5:1)
  onInfoSoft: '#7dd3fc', // sky-300 on sky-950 (8.3:1)

  focusRing: '#2dd4bf',
}

export const themes = {
  light: lightTokens,
  dark: darkTokens,
} as const

export type ThemeName = keyof typeof themes

/** Calculates relative luminance per WCAG 2.1 specs */
export function getRelativeLuminance(hex: string): number {
  const sanitized = hex.replace('#', '')
  const r = parseInt(sanitized.slice(0, 2), 16) / 255
  const g = parseInt(sanitized.slice(2, 4), 16) / 255
  const b = parseInt(sanitized.slice(4, 6), 16) / 255

  const toLinear = (c: number) => (c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4))
  return 0.2126 * toLinear(r) + 0.7152 * toLinear(g) + 0.0722 * toLinear(b)
}

/** Computes contrast ratio between two hex colors (returns value between 1 and 21) */
export function getContrastRatio(hex1: string, hex2: string): number {
  const l1 = getRelativeLuminance(hex1)
  const l2 = getRelativeLuminance(hex2)
  const lighter = Math.max(l1, l2)
  const darker = Math.min(l1, l2)
  return (lighter + 0.05) / (darker + 0.05)
}

export interface ContrastPairCheck {
  name: string
  fgKey: keyof ThemeColors
  bgKey: keyof ThemeColors
  minRatio: number // 4.5 for text, 3.0 for UI borders/components
  type: 'text' | 'ui'
}

export const DECLARED_CONTRAST_PAIRS: ContrastPairCheck[] = [
  // Primary text on surfaces
  { name: 'Text on Background', fgKey: 'text', bgKey: 'background', minRatio: 4.5, type: 'text' },
  { name: 'Text on Surface', fgKey: 'text', bgKey: 'surface', minRatio: 4.5, type: 'text' },
  { name: 'Text on Raised Surface', fgKey: 'text', bgKey: 'surfaceRaised', minRatio: 4.5, type: 'text' },

  // Muted text on surfaces
  { name: 'Muted Text on Background', fgKey: 'textMuted', bgKey: 'background', minRatio: 4.5, type: 'text' },
  { name: 'Muted Text on Surface', fgKey: 'textMuted', bgKey: 'surface', minRatio: 4.5, type: 'text' },
  { name: 'Muted Text on Raised Surface', fgKey: 'textMuted', bgKey: 'surfaceRaised', minRatio: 4.5, type: 'text' },

  // Accent and Accent-Soft
  { name: 'On-Accent on Accent', fgKey: 'onAccent', bgKey: 'accent', minRatio: 4.5, type: 'text' },
  { name: 'On-Accent-Soft on Accent-Soft (Selected Chips)', fgKey: 'onAccentSoft', bgKey: 'accentSoft', minRatio: 4.5, type: 'text' },

  // Feedback states: solid
  { name: 'On-Success on Success', fgKey: 'onSuccess', bgKey: 'success', minRatio: 4.5, type: 'text' },
  { name: 'On-Warning on Warning', fgKey: 'onWarning', bgKey: 'warning', minRatio: 4.5, type: 'text' },
  { name: 'On-Danger on Danger', fgKey: 'onDanger', bgKey: 'danger', minRatio: 4.5, type: 'text' },
  { name: 'On-Info on Info', fgKey: 'onInfo', bgKey: 'info', minRatio: 4.5, type: 'text' },

  // Feedback states: soft (chips, toasts, banners)
  { name: 'On-Success-Soft on Success-Soft', fgKey: 'onSuccessSoft', bgKey: 'successSoft', minRatio: 4.5, type: 'text' },
  { name: 'On-Warning-Soft on Warning-Soft', fgKey: 'onWarningSoft', bgKey: 'warningSoft', minRatio: 4.5, type: 'text' },
  { name: 'On-Danger-Soft on Danger-Soft', fgKey: 'onDangerSoft', bgKey: 'dangerSoft', minRatio: 4.5, type: 'text' },
  { name: 'On-Info-Soft on Info-Soft', fgKey: 'onInfoSoft', bgKey: 'infoSoft', minRatio: 4.5, type: 'text' },

  // Coloured text used directly on surfaces (labels, inline status)
  { name: 'Success Text on Surface', fgKey: 'success', bgKey: 'surface', minRatio: 4.5, type: 'text' },
  { name: 'Warning Text on Surface', fgKey: 'warning', bgKey: 'surface', minRatio: 4.5, type: 'text' },

  // Interactive UI borders and focus indicators
  { name: 'UI Border on Background', fgKey: 'border', bgKey: 'background', minRatio: 3.0, type: 'ui' },
  { name: 'UI Border on Surface', fgKey: 'border', bgKey: 'surface', minRatio: 3.0, type: 'ui' },
  { name: 'Focus Ring on Background', fgKey: 'focusRing', bgKey: 'background', minRatio: 3.0, type: 'ui' },
  { name: 'Focus Ring on Surface', fgKey: 'focusRing', bgKey: 'surface', minRatio: 3.0, type: 'ui' },
]

