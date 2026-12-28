import { lazy, Suspense } from 'react'
import { Route, Routes } from 'react-router-dom'
import Layout from './components/Layout'
import { Empty } from './components/ui'
import { SessionProvider } from './hooks/session'
import { DEMO } from './services/api'
import Campaigns from './pages/Campaigns'
import CampaignForm from './pages/CampaignForm'
import Discovery from './pages/Discovery'
import InfluencerDetails from './pages/InfluencerDetails'
import Login from './pages/Login'
import Monitor from './pages/Monitor'
import Outreach from './pages/Outreach'
import Overview from './pages/Overview'
import Reports from './pages/Reports'
import Responses from './pages/Responses'
import RunDetails from './pages/RunDetails'
import Settings from './pages/Settings'
import UploadList from './pages/UploadList'

const DemoLogin = lazy(() => import('./demo/DemoLogin'))

export default function App() {
  return (
    <SessionProvider login={DEMO ? <Suspense><DemoLogin /></Suspense> : <Login />}>
      <Routes>
        <Route element={<Layout />}>
          <Route index element={<Overview />} />
          <Route path="campaigns" element={<Campaigns />} />
          <Route path="campaigns/new" element={<CampaignForm />} />
          <Route path="campaigns/:id" element={<CampaignForm />} />
          <Route path="discovery" element={<Discovery />} />
          <Route path="upload" element={<UploadList />} />
          <Route path="influencers/:id" element={<InfluencerDetails />} />
          <Route path="outreach" element={<Outreach />} />
          <Route path="responses" element={<Responses />} />
          <Route path="monitor" element={<Monitor />} />
          <Route path="monitor/:id" element={<RunDetails />} />
          <Route path="reports" element={<Reports />} />
          <Route path="settings" element={<Settings />} />
          <Route path="*" element={<Empty title="Page not found" text="Choose a page from the menu." />} />
        </Route>
      </Routes>
    </SessionProvider>
  )
}
