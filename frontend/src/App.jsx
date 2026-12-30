import { Route, Routes } from 'react-router-dom'
import Layout from './components/Layout.jsx'
import ProtectedRoute from './components/ProtectedRoute.jsx'
import AIExplainerPage from './pages/AIExplainerPage.jsx'
import ComparePage from './pages/ComparePage.jsx'
import DashboardPage from './pages/DashboardPage.jsx'
import FundDetailPage from './pages/FundDetailPage.jsx'
import FundExplorerPage from './pages/FundExplorerPage.jsx'
import LandingPage from './pages/LandingPage.jsx'
import LoginPage from './pages/LoginPage.jsx'
import NotFoundPage from './pages/NotFoundPage.jsx'
import ProfilePage from './pages/ProfilePage.jsx'
import RegisterPage from './pages/RegisterPage.jsx'
import SavedComparisonsPage from './pages/SavedComparisonsPage.jsx'

export default function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<LandingPage />} />
        <Route path="login" element={<LoginPage />} />
        <Route path="register" element={<RegisterPage />} />
        <Route path="dashboard" element={<DashboardPage />} />
        <Route path="funds" element={<FundExplorerPage />} />
        <Route path="funds/:fundId" element={<FundDetailPage />} />
        <Route path="compare" element={<ComparePage />} />
        <Route path="ask" element={<AIExplainerPage />} />
        <Route
          path="saved"
          element={
            <ProtectedRoute>
              <SavedComparisonsPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="profile"
          element={
            <ProtectedRoute>
              <ProfilePage />
            </ProtectedRoute>
          }
        />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  )
}
