import { AlertOctagon } from 'lucide-react'
import { Component, type ErrorInfo, type ReactNode } from 'react'

export default class ErrorBoundary extends Component<{ children: ReactNode }, { error: Error | null }> {
  state = { error: null as Error | null }

  static getDerivedStateFromError(error: Error) {
    return { error }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error('UI crashed', error, info.componentStack)
  }

  render() {
    if (!this.state.error) return this.props.children
    return (
      <div className="grid min-h-dvh place-items-center bg-page p-6">
        <div className="w-full max-w-md rounded-3xl border border-line bg-surface p-8 text-center shadow-raised">
          <span className="mx-auto grid size-14 place-items-center rounded-2xl bg-red-50 text-[var(--status-critical)] dark:bg-red-500/10"><AlertOctagon className="size-7" /></span>
          <h1 className="mt-5 text-xl font-bold">Something went wrong</h1>
          <p className="mt-2 break-words text-sm text-muted">{this.state.error.message}</p>
          <button type="button" className="mt-6 inline-flex min-h-11 items-center justify-center rounded-xl bg-brand-600 px-5 text-sm font-semibold text-white shadow-sm transition hover:bg-brand-700" onClick={() => window.location.assign('/')}>
            Reload Predictara
          </button>
        </div>
      </div>
    )
  }
}
