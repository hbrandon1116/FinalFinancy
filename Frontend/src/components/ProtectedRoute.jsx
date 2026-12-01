import { Navigate, Outlet, useLocation } from 'react-router-dom'
import { useAuth } from '../hooks/useAuth'

function Cargando() {
  return (
    <div
      role="status"
      aria-live="polite"
      style={{ minHeight: '100vh', display: 'grid', placeItems: 'center', color: '#9aa4b2' }}
    >
      Cargando…
    </div>
  )
}

/** Solo permite el paso con sesión iniciada; si no, envía al login. */
export function ProtectedRoute() {
  const { usuario, cargando } = useAuth()
  const location = useLocation()
  if (cargando) return <Cargando />
  if (!usuario) return <Navigate to="/login" replace state={{ desde: location }} />
  return <Outlet />
}

/** Rutas de acceso (login/registro): con sesión activa redirige al dashboard. */
export function PublicOnlyRoute() {
  const { usuario, cargando } = useAuth()
  if (cargando) return <Cargando />
  if (usuario) return <Navigate to="/dashboard" replace />
  return <Outlet />
}

export default ProtectedRoute
