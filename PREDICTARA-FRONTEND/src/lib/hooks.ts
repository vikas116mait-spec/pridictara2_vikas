import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError, get } from './api'

/** Fetches a GET endpoint; keeps the previous data while reloading (no layout flash). */
export function useApi<T>(path: string | null, clearOnChange = false) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<ApiError | null>(null)
  const [loading, setLoading] = useState(Boolean(path))
  const seq = useRef(0)
  const [resolved, setResolved] = useState(path)

  const load = useCallback(async () => {
    if (!path) {
      // Nothing to show for "no selection": never leave the previous selection's data on screen.
      seq.current++
      setData(null)
      setResolved(null)
      setError(null)
      setLoading(false)
      return
    }
    const id = ++seq.current
    setLoading(true)
    try {
      const result = await get<T>(path)
      if (id === seq.current) {
        setData(result)
        setError(null)
      }
    } catch (e) {
      if (id === seq.current) setError(e instanceof ApiError ? e : new ApiError(0, String(e)))
    } finally {
      if (id === seq.current) {
        setResolved(path)
        setLoading(false)
      }
    }
  }, [path])

  useEffect(() => {
    load()
  }, [load])

  const changed = clearOnChange && path !== resolved
  return { data: changed ? null : data, error: changed ? null : error, loading: changed ? Boolean(path) : loading, reload: load, setData }
}

export function useTheme() {
  const [dark, setDark] = useState(() => document.documentElement.classList.contains('dark'))
  const toggle = useCallback(() => {
    setDark((d) => {
      const next = !d
      document.documentElement.classList.toggle('dark', next)
      document.documentElement.dataset.theme = next ? 'dark' : 'light'
      localStorage.setItem('predictara-theme', next ? 'dark' : 'light')
      return next
    })
  }, [])
  return { dark, toggle }
}

/** Counts seconds while `running` is true. */
export function useStopwatch(running: boolean, resetKey: unknown) {
  const [seconds, setSeconds] = useState(0)
  useEffect(() => {
    setSeconds(0)
  }, [resetKey])
  useEffect(() => {
    if (!running) return
    const t = setInterval(() => setSeconds((s) => s + 1), 1000)
    return () => clearInterval(t)
  }, [running])
  return seconds
}

/** Fired after a message is read or sent, so the nav's unread count refreshes. */
export const MESSAGES_CHANGED = 'predictara:messages-changed'
