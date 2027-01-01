import { createI18n } from 'vue-i18n'
import fr from './fr'
import en from './en'
import zh from './zh'

export type Lang = 'fr' | 'en' | 'zh'
export const LANGS: Lang[] = ['fr', 'en', 'zh']
export const LANG_LABELS: Record<Lang, string> = { fr: 'FR', en: 'EN', zh: '中文' }

function initialLang(): Lang {
  try {
    const saved = localStorage.getItem('nitobad.lang')
    if (saved === 'fr' || saved === 'en' || saved === 'zh') return saved
  } catch {
    /* storage unavailable */
  }
  const nav = navigator.language?.toLowerCase() ?? ''
  if (nav.startsWith('zh')) return 'zh'
  return nav.startsWith('fr') ? 'fr' : 'en'
}

export const i18n = createI18n({
  legacy: false,
  locale: initialLang(),
  fallbackLocale: 'en',
  messages: { fr, en, zh },
})

export function setLang(lang: Lang) {
  i18n.global.locale.value = lang
  document.documentElement.lang = lang === 'zh' ? 'zh-CN' : lang
  try {
    localStorage.setItem('nitobad.lang', lang)
  } catch {
    /* ignore */
  }
}
