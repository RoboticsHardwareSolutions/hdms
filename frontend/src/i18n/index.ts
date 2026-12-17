import { createI18n } from 'vue-i18n'
import ru from '@/locales/ru.json'
import en from '@/locales/en.json'

export const LOCALES = ['ru', 'en'] as const
export type Locale = (typeof LOCALES)[number]

export const DEFAULT_LOCALE: Locale = 'ru'
export const STORAGE_KEY = 'hdms.lang'

export const messages = { ru, en } as const

export const i18n = createI18n({
  legacy: false,
  locale: DEFAULT_LOCALE,
  fallbackLocale: 'en',
  messages,
})

/** Restores the language chosen earlier (localStorage) and syncs `<html lang>`. */
export function initLocale(): void {
  const saved = localStorage.getItem(STORAGE_KEY)
  if (isLocale(saved)) {
    i18n.global.locale.value = saved
  }
  applyHtmlLang()
}

export function setLocale(locale: Locale): void {
  i18n.global.locale.value = locale
  localStorage.setItem(STORAGE_KEY, locale)
  applyHtmlLang()
}

export function currentLocale(): Locale {
  const value = i18n.global.locale.value
  return isLocale(value) ? value : DEFAULT_LOCALE
}

function isLocale(value: unknown): value is Locale {
  return typeof value === 'string' && (LOCALES as readonly string[]).includes(value)
}

function applyHtmlLang(): void {
  document.documentElement.lang = currentLocale()
}
