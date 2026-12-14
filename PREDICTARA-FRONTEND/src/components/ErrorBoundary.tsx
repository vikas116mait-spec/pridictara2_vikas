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
      <div className="grid min-h-screen place-items-center p-6">
        <div className="max-w-md text-center">
          <AlertOctagon className="mx-auto size-10 text-[var(--status-critical)]" />
          <h1 className="mt-4 text-xl font-semibold">Something went wrong</h1>
          <p className="mt-2 text-sm text-[var(--text-secondary)]">{this.state.error.message}</p>
          <button className="mt-6 rounded-xl bg-brand-600 px-4 py-2 text-sm font-medium text-white" onClick={() => window.location.assign('/')}>
            Reload Predictara
          </button>
        </div>
      </div>
    )
  }
}
