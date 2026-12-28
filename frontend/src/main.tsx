import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { lazy, StrictMode, Suspense } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import App from './App'
import { NotifyProvider } from './hooks/action'
import './index.css'
import { ApiError, DEMO, token } from './services/api'

const Landing = lazy(() => import('./demo/Landing'))
// The public demo shows the architecture page first and keeps the dashboard under /demo.
const landing = DEMO && !/^\/demo(\/|$)/.test(location.pathname)
if (DEMO && !landing && !token.get()) token.set('demo')

const client = new QueryClient({
  defaultOptions: { queries: { staleTime: 5000, refetchOnWindowFocus: true, retry: (n, e) => n < 2 && !(e instanceof ApiError && e.status >= 400 && e.status < 500) } },
})
createRoot(document.getElementById('root')!).render(
  <StrictMode>
    {landing ? <Suspense><Landing /></Suspense> : (
      <QueryClientProvider client={client}><BrowserRouter basename={DEMO ? '/demo' : '/'}><NotifyProvider><App /></NotifyProvider></BrowserRouter></QueryClientProvider>
    )}
  </StrictMode>,
)
