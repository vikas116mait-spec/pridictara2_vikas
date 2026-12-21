import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
// Self-hosted fonts (bundled, so the security policy can keep font-src 'self'). Devanagari loads only for Hindi text.
import '@fontsource-variable/plus-jakarta-sans/wght.css'
import '@fontsource-variable/noto-sans-devanagari/wght.css'
import App from './App'
import ErrorBoundary from './components/ErrorBoundary'
import './index.css'
import { AuthProvider } from './lib/auth'
import LanguageProvider from './components/LanguageProvider'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <ErrorBoundary>
      <AuthProvider>
        <LanguageProvider>
          <App />
        </LanguageProvider>
      </AuthProvider>
    </ErrorBoundary>
  </StrictMode>,
)
