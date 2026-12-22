import { BrowserRouter, Route, Routes } from 'react-router-dom'
import { useRunway } from '@/data/useRunway'
import { DEMO } from '@/data/mode'
import { AppStateProvider } from '@/state/AppState'
import { ClassPage } from '@/screens/ClassPage'
import { Classes } from '@/screens/Classes'
import { PublicOnly, RequireAuth } from '@/components/AuthGate'
import { RouteAnnouncer } from '@/components/RouteAnnouncer'
import { Connect } from '@/screens/Connect'
import { Home } from '@/screens/Home'
import { Login } from '@/screens/Login'
import { Notifications } from '@/screens/Notifications'
import { StudyBuddy } from '@/screens/StudyBuddy'
import { Plan } from '@/screens/Plan'
import { Glance } from '@/screens/Glance'
import { Register } from '@/screens/Register'
import { Admin } from '@/screens/Admin'
import { Settings } from '@/screens/Settings'
import { Supporter } from '@/screens/Supporter'
import { SupporterSummary } from '@/screens/SupporterSummary'
import { NotFound } from '@/screens/NotFound'
import { Join } from '@/screens/Join'

export default function App() {
  // Demo mode reads design/data/demo-data.json; load it once before the first screen. Real mode starts at once.
  const { data } = useRunway()
  if (DEMO && !data) return <div className="app" aria-busy="true" />
  return (
    <AppStateProvider>
      <BrowserRouter>
        <RouteAnnouncer />
        <Routes>
          <Route element={<PublicOnly />}>
            <Route path="/login" element={<Login />} />
            <Route path="/register" element={<Register />} />
          </Route>
          {/* Open to everyone: the page itself handles signed out, supporter, and student (INTERACTIONS 08c). */}
          <Route path="/join" element={<Join />} />
          <Route path="/join/:code" element={<Join />} />
          <Route element={<RequireAuth roles={['supporter']} />}>
            <Route path="/supporter" element={<Supporter />} />
            <Route path="/supporter/students/:id" element={<SupporterSummary />} />
          </Route>
          <Route element={<RequireAuth roles={['admin']} />}>
            <Route path="/admin" element={<Admin />} />
            <Route path="/admin/:section" element={<Admin />} />
          </Route>
          <Route element={<RequireAuth roles={['student']} />}>
            <Route path="/" element={<Home />} />
            <Route path="/plan" element={<Plan />} />
            <Route path="/plan/glance" element={<Glance />} />
            <Route path="/classes" element={<Classes />} />
            <Route path="/classes/:key" element={<ClassPage />} />
            <Route path="/notifications" element={<Notifications />} />
            <Route path="/study-buddy" element={<StudyBuddy />} />
            <Route path="/connect" element={<Connect />} />
            <Route path="/settings" element={<Settings />} />
            <Route path="/settings/:section" element={<Settings />} />
            <Route path="*" element={<NotFound />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </AppStateProvider>
  )
}
