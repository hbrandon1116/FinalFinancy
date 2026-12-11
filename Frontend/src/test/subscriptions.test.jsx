import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { vi } from 'vitest'

import { AuthContext } from '../context/authContextInstance'
import Suscripcion from '../pages/Suscripcion'
import AdminSuscripciones from '../pages/AdminSuscripciones'
import { AdminRoute } from '../components/ProtectedRoute'

const apiMocks = vi.hoisted(() => ({
  miEstado: vi.fn(),
  misPagos: vi.fn(),
  misEventos: vi.fn(),
  reportarPago: vi.fn(),
  adminAccess: vi.fn(),
  adminListar: vi.fn(),
  adminDetalle: vi.fn(),
  adminPagos: vi.fn(),
  adminAuditoria: vi.fn(),
  adminAprobarPago: vi.fn(),
  adminRechazarPago: vi.fn(),
  adminAnularPago: vi.fn(),
  adminSuspender: vi.fn(),
  adminReactivar: vi.fn(),
  adminExtender: vi.fn(),
}))

vi.mock('../services/finance', () => ({ suscripcionesApi: apiMocks }))
vi.mock('../services/api', async () => {
  const actual = await vi.importActual('../services/api')
  return { ...actual, mensajeDeError: (e, d) => e?.message || d || 'error' }
})

vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual('react-router-dom')
  return { ...actual, useOutletContext: () => ({ toggleSidebar: vi.fn() }) }
})

function renderWithAuth(ui, { usuario = { id: 'u1' }, puedeGestionarSuscripciones = false } = {}) {
  return render(
    <AuthContext.Provider value={{ usuario, cargando: false, cargandoPermisoAdmin: false, puedeGestionarSuscripciones, iniciarSesion: vi.fn(), registrarse: vi.fn(), cerrarSesion: vi.fn(), consultarPermisoAdmin: vi.fn() }}>
      <MemoryRouter initialEntries={['/']}>
        <Routes>
          <Route path="/" element={ui} />
          <Route path="/dashboard" element={<div>dashboard-home</div>} />
        </Routes>
      </MemoryRouter>
    </AuthContext.Provider>
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  apiMocks.misPagos.mockResolvedValue([])
  apiMocks.misEventos.mockResolvedValue([])
})

test('renderiza estado pending de suscripci?n', async () => {
  apiMocks.miEstado.mockResolvedValue({ has_subscription: true, status: 'pending', access_allowed: false, access_state: 'pending', coverage_start: null, coverage_end: null, days_remaining: 0, message: 'Pendiente' })
  renderWithAuth(<Suscripcion />, { })
  expect(await screen.findByText('Estado actual')).toBeInTheDocument()
  expect(screen.getByText('Pendiente')).toBeInTheDocument()
})

test('renderiza estado active', async () => {
  apiMocks.miEstado.mockResolvedValue({ has_subscription: true, status: 'active', access_allowed: true, access_state: 'active', coverage_start: '2026-04-01', coverage_end: '2026-04-30', days_remaining: 10, message: 'Activa' })
  renderWithAuth(<Suscripcion />)
  expect(await screen.findByText('Activa')).toBeInTheDocument()
})

test('muestra error de carga de API', async () => {
  apiMocks.miEstado.mockRejectedValue(new Error('fallo'))
  renderWithAuth(<Suscripcion />)
  expect(await screen.findByRole('alert')).toHaveTextContent('fallo')
})

test('evita doble env?o al reportar pago', async () => {
  const user = userEvent.setup()
  let resolvePost
  apiMocks.miEstado.mockResolvedValue({ has_subscription: true, status: 'pending', access_allowed: false, access_state: 'pending', coverage_start: null, coverage_end: null, days_remaining: 0, message: 'Pendiente' })
  apiMocks.reportarPago.mockImplementation(() => new Promise((r) => { resolvePost = r }))
  renderWithAuth(<Suscripcion />)
  const btn = await screen.findByRole('button', { name: 'Reportar pago' })
  await user.click(btn)
  await user.click(btn)
  expect(apiMocks.reportarPago).toHaveBeenCalledTimes(1)
  resolvePost({ id: 'p1' })
})

test('ruta admin bloquea usuario sin permiso', async () => {
  render(
    <AuthContext.Provider value={{ usuario: { id: 'u1' }, cargando: false, cargandoPermisoAdmin: false, puedeGestionarSuscripciones: false, iniciarSesion: vi.fn(), registrarse: vi.fn(), cerrarSesion: vi.fn(), consultarPermisoAdmin: vi.fn() }}>
      <MemoryRouter initialEntries={['/admin/suscripciones']}>
        <Routes>
          <Route element={<AdminRoute />}>
            <Route path="/admin/suscripciones" element={<div>admin-page</div>} />
          </Route>
          <Route path="/dashboard" element={<div>dashboard-home</div>} />
        </Routes>
      </MemoryRouter>
    </AuthContext.Provider>
  )
  expect(await screen.findByText('dashboard-home')).toBeInTheDocument()
})

test('admin puede ver detalle y auditor?a', async () => {
  apiMocks.adminListar.mockResolvedValue([{ id: 's1', user_full_name: 'Ana', user_email: 'ana@test.com', status: 'pending', coverage_start: null, coverage_end: null, plan_amount: '10000.00' }])
  apiMocks.adminDetalle.mockResolvedValue({ id: 's1', user_full_name: 'Ana', user_email: 'ana@test.com', status: 'pending', coverage_start: null, coverage_end: null, plan_amount: '10000.00' })
  apiMocks.adminPagos.mockResolvedValue([])
  apiMocks.adminAuditoria.mockResolvedValue([{ id: 'a1', action: 'payment_approved', actor_id: null, reason: 'ok', created_at: '2026-04-10', before: {}, after: {} }])
  const user = userEvent.setup()
  renderWithAuth(<AdminSuscripciones />, { puedeGestionarSuscripciones: true })
  await user.click(await screen.findByRole('button', { name: 'Ver' }))
  expect(await screen.findByText('Auditor?a')).toBeInTheDocument()
  expect(await screen.findByText('Sistema')).toBeInTheDocument()
})
