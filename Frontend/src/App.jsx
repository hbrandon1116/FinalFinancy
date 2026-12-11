import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'

import MainLayout from './layouts/MainLayout'
import { AuthProvider } from './context/AuthContext'
import { AdminRoute, ProtectedRoute, PublicOnlyRoute } from './components/ProtectedRoute'
import Login from './pages/Login'
import Registro from './pages/Registro'
import Dashboard from './pages/Dashboard'
import Movimientos from './pages/Movimientos'
import Reportes from './pages/Reportes'
import Ahorro from './pages/Ahorro'
import Presupuestos from './pages/Presupuestos'
import Ajustes from './pages/Ajustes'
import Suscripcion from './pages/Suscripcion'
import AdminSuscripciones from './pages/AdminSuscripciones'

/**
 * App
 *
 * Responsable únicamente de la configuración del enrutado.
 * No contiene lógica de negocio ni interfaz: cada vista vive en su página y
 * la estructura común en layouts/MainLayout.jsx.
 *
 * Las rutas de la aplicación están protegidas por ProtectedRoute y las de
 * acceso por PublicOnlyRoute (ver context/AuthContext.jsx).
 */
function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <Routes>
          <Route path="/" element={<Navigate to="/dashboard" replace />} />

          {/* Rutas públicas (redirigen al dashboard si ya hay sesión). */}
          <Route element={<PublicOnlyRoute />}>
            <Route path="/login" element={<Login />} />
            <Route path="/registro" element={<Registro />} />
          </Route>

          {/* Rutas de la aplicación: requieren sesión y comparten MainLayout. */}
          <Route element={<ProtectedRoute />}>
            <Route element={<MainLayout />}>
              <Route path="/dashboard" element={<Dashboard />} />
              <Route path="/movimientos" element={<Movimientos />} />
              <Route path="/reportes" element={<Reportes />} />
              <Route path="/ahorro" element={<Ahorro />} />
              <Route path="/presupuestos" element={<Presupuestos />} />
              <Route path="/ajustes" element={<Ajustes />} />
              <Route path="/suscripcion" element={<Suscripcion />} />
              <Route element={<AdminRoute />}>
                <Route path="/admin/suscripciones" element={<AdminSuscripciones />} />
              </Route>
            </Route>
          </Route>

          <Route path="*" element={<Navigate to="/dashboard" replace />} />
        </Routes>
      </AuthProvider>
    </BrowserRouter>
  )
}

export default App