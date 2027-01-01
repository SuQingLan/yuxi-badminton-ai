/** Public website build (GitHub Pages): no backend, the analysis app is replaced by an install guide. */
export const SITE = import.meta.env.VITE_SITE === '1'
/** This localized fork (based on NitoMatch, AGPL-3.0). */
export const REPO_URL = 'https://github.com/SuQingLan/yuxi-badminton-ai'
/** "0.1.0-beta" (package.json) */
export const VERSION = __APP_VERSION__
/** a beta version: the website and the app say "Beta" rather than a number */
export const BETA = /-beta\b/.test(VERSION)
/** for display: "Beta", or "v1.0" (the patch number only matters in the changelog) */
export const VERSION_LABEL = BETA ? 'Beta' : `v${VERSION.split('-')[0].split('.').slice(0, 2).join('.')}`
