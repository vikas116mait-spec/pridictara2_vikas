import { lazy, Suspense, type ReactNode } from 'react'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import Layout from './components/Layout'
import { Spinner } from './components/ui'
import { HOME_BY_ROLE, useAuth } from './lib/auth'
import type { Role } from './lib/types'
import { LoginPage, RegisterPage } from './pages/Auth'

const Platform = lazy(() => import('./pages/admin/Platform'))
const Activity = lazy(() => import('./pages/admin/Platform').then(m => ({ default: m.Activity })))
const OwnerSetup = lazy(() => import('./pages/admin/Platform').then(m => ({ default: m.OwnerSetup })))
const AdminHome = lazy(() => import('./pages/admin/AdminPages').then((m) => ({ default: m.AdminHome })))
const ImportStudents = lazy(() => import('./pages/admin/ImportStudents'))
const UsersPage = lazy(() => import('./pages/admin/AdminPages').then((m) => ({ default: m.UsersPage })))
const ParentPage = lazy(() => import('./pages/ParentPage'))
const MessagesPage = lazy(() => import('./pages/Messages'))
const ClassesPage = lazy(() => import('./pages/teacher/Classes').then((m) => ({ default: m.ClassesPage })))
const ClassDetailPage = lazy(() => import('./pages/teacher/Classes').then((m) => ({ default: m.ClassDetailPage })))
const PracticePage = lazy(() => import('./pages/PracticePage'))
const ReportPage = lazy(() => import('./pages/ReportPage'))
const FollowupPage = lazy(() => import('./pages/FollowupPage'))
const FollowupsQueue = lazy(() => import('./pages/teacher/Followups'))
const StartDiagnostic = lazy(() => import('./pages/StartDiagnostic'))
const StudentDashboard = lazy(() => import('./pages/StudentDashboard'))
const ClassAnalytics = lazy(() => import('./pages/teacher/ClassAnalytics'))
const Today = lazy(() => import('./pages/teacher/Today'))
const TeacherQuestions = lazy(() => import('./pages/teacher/TeacherQuestions'))
const Curriculum = lazy(() => import('./pages/teacher/Curriculum'))
const ReviewQueue = lazy(() => import('./pages/teacher/ReviewQueue'))
const WeeklyReport = lazy(() => import('./pages/teacher/WeeklyReport'))
const AdaptiveTest = lazy(() => import('./pages/TestRunners').then((m) => ({ default: m.AdaptiveTest })))
const ClassicTest = lazy(() => import('./pages/TestRunners').then((m) => ({ default: m.ClassicTest })))

function Protected({ roles, children }: { roles?: Role[]; children: ReactNode }) {
  const { user, loading } = useAuth()
  if (loading) return <Spinner />
  if (!user) return <Navigate to="/login" replace />
  if (roles && !roles.includes(user.role)) return <Navigate to={HOME_BY_ROLE[user.role]} replace />
  return <>{children}</>
}

function Home() {
  const { user, loading } = useAuth()
  if (loading) return <Spinner />
  return <Navigate to={user ? HOME_BY_ROLE[user.role] : '/login'} replace />
}

function PublicOnly({ children }: { children: ReactNode }) {
  const { user, loading } = useAuth()
  if (loading) return <Spinner />
  return user ? <Navigate to={HOME_BY_ROLE[user.role]} replace /> : <>{children}</>
}

const STAFF: Role[] = ['TEACHER', 'ADMIN']

export default function App() {
  return (
    <BrowserRouter>
      <Suspense fallback={<Spinner />}>
      <Routes>
        <Route path="/owner-setup" element={<PublicOnly><OwnerSetup /></PublicOnly>} />
        <Route path="/super-admin/login" element={<PublicOnly><LoginPage key="owner" superAdmin /></PublicOnly>} />
        <Route path="/login" element={<PublicOnly><LoginPage /></PublicOnly>} />
        <Route path="/register" element={<PublicOnly><RegisterPage /></PublicOnly>} />
        <Route element={<Protected><Layout /></Protected>}>
          <Route path="/student" element={<Protected roles={['STUDENT']}><StudentDashboard /></Protected>} />
          <Route path="/diagnostic/new" element={<Protected roles={['STUDENT']}><StartDiagnostic /></Protected>} />
          <Route path="/test/classic/:sessionId" element={<Protected roles={['STUDENT']}><ClassicTest /></Protected>} />
          <Route path="/test/adaptive/:sessionId" element={<Protected roles={['STUDENT']}><AdaptiveTest /></Protected>} />
          <Route path="/practice" element={<Protected roles={['STUDENT']}><PracticePage /></Protected>} />
          <Route path="/report/:reportId" element={<ReportPage />} />
          <Route path="/followup/:followupId" element={<FollowupPage />} />
          <Route path="/teacher/followups" element={<Protected roles={STAFF}><FollowupsQueue /></Protected>} />
          <Route path="/students/:studentId" element={<StudentDashboard />} />
          <Route path="/parent" element={<Protected roles={['PARENT']}><ParentPage /></Protected>} />
          <Route path="/teacher/today" element={<Protected roles={STAFF}><Today /></Protected>} />
          <Route path="/teacher" element={<Protected roles={STAFF}><ReviewQueue /></Protected>} />
          <Route path="/teacher/classes" element={<Protected roles={STAFF}><ClassesPage /></Protected>} />
          <Route path="/teacher/classes/:classId" element={<Protected roles={STAFF}><ClassDetailPage /></Protected>} />
          <Route path="/messages" element={<Protected roles={['PARENT', ...STAFF]}><MessagesPage /></Protected>} />
          <Route path="/teacher/analytics" element={<Protected roles={STAFF}><ClassAnalytics /></Protected>} />
          <Route path="/teacher/weekly" element={<Protected roles={STAFF}><WeeklyReport /></Protected>} />
          <Route path="/teacher/questions" element={<Protected roles={[...STAFF,'SUPER_ADMIN']}><TeacherQuestions /></Protected>} />
          <Route path="/teacher/curriculum" element={<Protected roles={[...STAFF,'SUPER_ADMIN']}><Curriculum /></Protected>} />
          <Route path="/platform" element={<Protected roles={['SUPER_ADMIN']}><Platform /></Protected>} />
          <Route path="/platform/activity" element={<Protected roles={['SUPER_ADMIN']}><Activity /></Protected>} />
          <Route path="/admin" element={<Protected roles={['ADMIN']}><AdminHome /></Protected>} />
          <Route path="/admin/import" element={<Protected roles={['ADMIN']}><ImportStudents /></Protected>} />
          <Route path="/admin/users" element={<Protected roles={['ADMIN']}><UsersPage /></Protected>} />
        </Route>
        <Route path="*" element={<Home />} />
      </Routes>
      </Suspense>
    </BrowserRouter>
  )
}
