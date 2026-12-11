/**
 * services/finance.js
 *
 * Funciones de acceso a cada recurso de la API. Devuelven los datos crudos del
 * contrato; los contextos los adaptan con services/adapters.js.
 */

import { get, post, patch, remove, postIdempotente, listarTodo } from './api'

export const authApi = {
  login: (email, password) =>
    post('/auth/login/', { email, password }, { auth: false }),
  register: (datos) => post('/auth/register/', datos, { auth: false }),
  logout: () => post('/auth/logout/', undefined, { auth: false, csrf: true }),
  me: () => get('/users/me/'),
}

export const categoriasApi = {
  listar: () => listarTodo('/categories/'),
  crear: (datos) => post('/categories/', datos),
}

export const movimientosApi = {
  listar: () => listarTodo('/movements/'),
  crear: (datos) => postIdempotente('/movements/', datos),
  editar: (id, datos) => patch(`/movements/${id}/`, datos),
  eliminar: (id) => remove(`/movements/${id}/`),
}

export const presupuestosApi = {
  listar: (periodo) => listarTodo('/budgets/', { period: periodo }),
  crear: (datos) => post('/budgets/', datos),
  editar: (id, datos) => patch(`/budgets/${id}/`, datos),
  eliminar: (id) => remove(`/budgets/${id}/`),
}

export const metasApi = {
  listar: () => listarTodo('/savings-goals/'),
  crear: (datos) => post('/savings-goals/', datos),
  editar: (id, datos) => patch(`/savings-goals/${id}/`, datos),
  archivar: (id) => remove(`/savings-goals/${id}/`),
  aportes: (id) => listarTodo(`/savings-goals/${id}/contributions/`),
  aportar: (id, datos) =>
    postIdempotente(`/savings-goals/${id}/contributions/`, datos),
}

export const fondosApi = {
  obtener: () => get('/savings-fund/'),
  inicializar: () => post('/savings-fund/', {}),
  aportes: () => listarTodo('/savings-fund/contributions/'),
  movimientos: () => listarTodo('/savings-fund/movements/'),
  aportar: (datos) =>
    postIdempotente('/savings-fund/contributions/', datos),
  retirar: (datos) =>
    postIdempotente('/savings-fund/withdrawals/', datos),
  anularAporte: (id) => remove(`/savings-fund/contributions/${id}/`),
}

export const analiticaApi = {
  dashboard: (params) => get('/dashboard/summary/', { params }),
  reportes: (params) => get('/reports/overview/', { params }),
}

export const suscripcionesApi = {
  miEstado: () => get('/subscriptions/me/'),
  misPagos: () => get('/subscriptions/me/payments/'),
  reportarPago: (datos) => postIdempotente('/subscriptions/me/payments/', datos),
  misEventos: () => get('/subscriptions/me/events/'),
  adminAccess: () => get('/subscriptions/admin/access/'),
  adminDetalle: (id) => get(`/admin/subscriptions/${id}/`),
  adminPagos: (id) => get(`/admin/subscriptions/${id}/payments/`),
  adminRegistrarPago: (id, datos) => postIdempotente(`/admin/subscriptions/${id}/payments/`, datos),
  adminAprobarPago: (id, datos) => post(`/admin/subscription-payments/${id}/approve/`, datos || {}),
  adminRechazarPago: (id, datos) => post(`/admin/subscription-payments/${id}/reject/`, datos),
  adminAnularPago: (id, datos) => post(`/admin/subscription-payments/${id}/void/`, datos),
  adminSuspender: (id, datos) => post(`/admin/subscriptions/${id}/suspend/`, datos),
  adminReactivar: (id, datos) => post(`/admin/subscriptions/${id}/reactivate/`, datos || {}),
  adminExtender: (id, datos) => postIdempotente(`/admin/subscriptions/${id}/extensions/`, datos),
  adminAuditoria: (id) => get(`/admin/subscriptions/${id}/audit/`),
}
