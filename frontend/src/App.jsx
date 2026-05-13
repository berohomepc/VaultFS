import { Routes, Route, Navigate } from 'react-router-dom'
import { useAuthStore } from './stores/authStore'
import LoginPage from './pages/LoginPage'
import RegisterPage from './pages/RegisterPage'
import FileBrowserPage from './pages/FileBrowserPage'
import SettingsPage from './pages/SettingsPage'
import AuditPage from './pages/AuditPage'
import LinksPage from './pages/LinksPage'
import AuthGuard from './components/AuthGuard'
import ThemeProvider from './components/ThemeProvider'

function RedirectIfAuthed({ children }) {
  const { accessToken } = useAuthStore()
  return accessToken ? <Navigate to="/" replace /> : children
}

export default function App() {
  return (
    <ThemeProvider>
      <Routes>
        <Route
          path="/login"
          element={
            <RedirectIfAuthed>
              <LoginPage />
            </RedirectIfAuthed>
          }
        />
        <Route
          path="/register"
          element={
            <RedirectIfAuthed>
              <RegisterPage />
            </RedirectIfAuthed>
          }
        />
        <Route
          path="/settings"
          element={
            <AuthGuard>
              <SettingsPage />
            </AuthGuard>
          }
        />
        <Route
          path="/settings/audit"
          element={
            <AuthGuard>
              <AuditPage />
            </AuthGuard>
          }
        />
        <Route
          path="/settings/links"
          element={
            <AuthGuard>
              <LinksPage />
            </AuthGuard>
          }
        />
        <Route
          path="/*"
          element={
            <AuthGuard>
              <FileBrowserPage />
            </AuthGuard>
          }
        />
      </Routes>
    </ThemeProvider>
  )
}
