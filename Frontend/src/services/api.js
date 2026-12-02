/**
 * services/api.js
 *
 * Punto único de comunicación con la API de Django REST Framework
 * (docs/backend/api-contract.md).
 *
 * - El access token vive solo en memoria (nunca en localStorage).
 * - El refresh token viaja en una cookie HttpOnly; para usarla se envía el
 *   header X-CSRFToken (double-submit de Django).
 * - Ante un 401 se intenta renovar la sesión una sola vez y se reintenta.
 * - Las creaciones financieras usan Idempotency-Key y se reintentan con la
 *   misma clave si falla la red.
 */

/** URL base de la API. Se toma del archivo .env (ver .env.example). */
export const API_BASE_URL = (
  import.meta.env.VITE_API_URL || 'http://localhost:8000/api/v1'
).replace(/\/+$/, '')

/** Error normalizado de la API (contrato §1.5). */
export class ApiError extends Error {
  constructor({ status, code, message, details }) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.details = details || null
  }
}

let accessToken = null
let onSessionLost = null
let refreshPromise = null

export const setAccessToken = (token) => {
  accessToken = token || null
}
export const getAccessToken = () => accessToken

/** Registra qué hacer cuando la sesión no se puede renovar. */
export const setSessionLostHandler = (handler) => {
  onSessionLost = handler
}

function leerCookie(nombre) {
  const par = document.cookie
    .split('; ')
    .find((fila) => fila.startsWith(`${nombre}=`))
  return par ? decodeURIComponent(par.split('=').slice(1).join('=')) : null
}

async function asegurarCsrf() {
  if (!leerCookie('csrftoken')) {
    await fetch(`${API_BASE_URL}/auth/csrf/`, { credentials: 'include' })
  }
  return leerCookie('csrftoken')
}

async function parsearRespuesta(respuesta) {
  if (respuesta.status === 204) return null
  const texto = await respuesta.text()
  if (!texto) return null
  try {
    return JSON.parse(texto)
  } catch {
    return null
  }
}

function construirError(respuesta, cuerpo) {
  const error = cuerpo?.error
  return new ApiError({
    status: respuesta.status,
    code: error?.code || 'http_error',
    message: error?.message || 'Ocurrió un error inesperado.',
    details: error?.details,
  })
}

/** Intenta obtener un nuevo access token con la cookie de refresh. */
export function renovarSesion() {
  if (!refreshPromise) {
    refreshPromise = (async () => {
      try {
        const csrf = await asegurarCsrf()
        const respuesta = await fetch(`${API_BASE_URL}/auth/refresh/`, {
          method: 'POST',
          credentials: 'include',
          headers: { 'X-CSRFToken': csrf || '', Accept: 'application/json' },
        })
        const cuerpo = await parsearRespuesta(respuesta)
        if (!respuesta.ok) throw construirError(respuesta, cuerpo)
        setAccessToken(cuerpo.access)
        return cuerpo
      } finally {
        refreshPromise = null
      }
    })()
  }
  return refreshPromise
}

/**
 * Petición HTTP genérica.
 *
 * @param {string} path
 * @param {object} [options]
 * @param {string} [options.method]
 * @param {unknown} [options.body]
 * @param {Record<string,string|number|undefined>} [options.params]
 * @param {string} [options.idempotencyKey]
 * @param {boolean} [options.auth=true]  Enviar el access token.
 * @param {boolean} [options.csrf=false] Enviar X-CSRFToken (login/logout).
 * @param {Response} [options.raw]       Devolver también los headers.
 */
async function request(path, options = {}, reintentado = false) {
  const {
    method = 'GET',
    body,
    params,
    idempotencyKey,
    auth = true,
    csrf = false,
    signal,
    withHeaders = false,
  } = options

  const url = new URL(`${API_BASE_URL}${path}`, window.location.origin)
  Object.entries(params || {}).forEach(([clave, valor]) => {
    if (valor !== undefined && valor !== null && valor !== '') {
      url.searchParams.set(clave, valor)
    }
  })

  const headers = { Accept: 'application/json' }
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  if (auth && accessToken) headers.Authorization = `Bearer ${accessToken}`
  if (idempotencyKey) headers['Idempotency-Key'] = idempotencyKey
  if (csrf) headers['X-CSRFToken'] = (await asegurarCsrf()) || ''

  let respuesta
  try {
    respuesta = await fetch(url, {
      method,
      headers,
      credentials: 'include',
      body: body !== undefined ? JSON.stringify(body) : undefined,
      signal,
    })
  } catch (error) {
    if (error?.name === 'AbortError') throw error
    throw new ApiError({
      status: 0,
      code: 'network_error',
      message: 'No se pudo conectar con el servidor. Revisa tu conexión.',
    })
  }

  const cuerpo = await parsearRespuesta(respuesta)

  if (respuesta.status === 401 && auth && !reintentado) {
    try {
      await renovarSesion()
    } catch {
      setAccessToken(null)
      if (onSessionLost) onSessionLost()
      throw construirError(respuesta, cuerpo)
    }
    return request(path, options, true)
  }

  if (!respuesta.ok) throw construirError(respuesta, cuerpo)
  if (withHeaders) {
    return {
      data: cuerpo,
      replayed: respuesta.headers.get('Idempotent-Replay') === 'true',
    }
  }
  return cuerpo
}

export const get = (path, options) => request(path, { ...options, method: 'GET' })
export const post = (path, body, options) =>
  request(path, { ...options, method: 'POST', body })
export const patch = (path, body, options) =>
  request(path, { ...options, method: 'PATCH', body })
export const remove = (path, options) =>
  request(path, { ...options, method: 'DELETE' })

const esperar = (ms) => new Promise((resolve) => setTimeout(resolve, ms))

/**
 * POST financiero con Idempotency-Key. Si falla la red o el servidor
 * responde 5xx se reintenta con la MISMA clave: el backend reproduce la
 * respuesta original en lugar de crear un movimiento duplicado.
 */
export async function postIdempotente(path, body, { intentos = 3 } = {}) {
  const idempotencyKey = crypto.randomUUID()
  let ultimoError
  for (let intento = 0; intento < intentos; intento += 1) {
    try {
      return await request(path, {
        method: 'POST',
        body,
        idempotencyKey,
      })
    } catch (error) {
      ultimoError = error
      const reintentable =
        error instanceof ApiError && (error.status === 0 || error.status >= 500)
      if (!reintentable || intento === intentos - 1) throw error
      await esperar(400 * (intento + 1))
    }
  }
  throw ultimoError
}

/** Descarga todas las páginas de un listado paginado (máx. 100 por página). */
export async function listarTodo(path, params = {}, { maxPaginas = 50 } = {}) {
  const resultados = []
  let extra = null
  for (let pagina = 1; pagina <= maxPaginas; pagina += 1) {
    const datos = await get(path, {
      params: { ...params, page: pagina, page_size: 100 },
    })
    resultados.push(...datos.results)
    if (!extra) {
      const { count, next, previous, results, ...resto } = datos // eslint-disable-line no-unused-vars
      extra = resto
    }
    if (!datos.next) break
  }
  return { results: resultados, ...extra }
}

/** Mensaje legible para mostrar al usuario a partir de cualquier error. */
export function mensajeDeError(error, porDefecto = 'Ocurrió un error inesperado.') {
  if (!(error instanceof ApiError)) return porDefecto
  const detalles = error.details
  if (detalles && typeof detalles === 'object') {
    const primero = Object.values(detalles).flat().find((v) => typeof v === 'string')
    if (primero) return primero
  }
  return error.message || porDefecto
}

export default {
  API_BASE_URL,
  get,
  post,
  patch,
  remove,
  postIdempotente,
  listarTodo,
}
