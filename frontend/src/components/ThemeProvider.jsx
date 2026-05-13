import { useLayoutEffect } from 'react'
import { useThemeStore } from '../stores/themeStore'

export default function ThemeProvider({ children }) {
  const theme = useThemeStore((s) => s.theme)

  useLayoutEffect(() => {
    const root = document.documentElement
    const mq = window.matchMedia('(prefers-color-scheme: dark)')

    const apply = (t) => {
      if (t === 'dark') root.classList.add('dark')
      else if (t === 'light') root.classList.remove('dark')
      else root.classList.toggle('dark', mq.matches)
    }

    apply(theme)

    if (theme === 'system') {
      const handler = () => apply('system')
      mq.addEventListener('change', handler)
      return () => mq.removeEventListener('change', handler)
    }
  }, [theme])

  return <>{children}</>
}
