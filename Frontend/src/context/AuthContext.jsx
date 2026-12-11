import { useCallback, useEffect, useMemo, useState } from 'react'
import { AuthContext } from './authContextInstance'
import {
  renovarSesion,
  setAccessToken,
  setSessionLostHandler,
} from '../services/api'
import { authApi, suscripcionesApi } from '../services/finance'

/**
 * AuthProvider
 *
 * Gestiona la sesi?n: al cargar la app intenta restaurarla con la cookie de
 * refresh (HttpOnly); el access token se guarda solo en memoria.
 */
export function AuthProvider({ children }) {
  const [usuario, setUsuario] = useState(null)
  const [cargando, setCargando] = useState(true)
  const [puedeGestionarSuscripciones, setPuedeGestionarSuscripciones] = useState(false)
  const [cargandoPermisoAdmin, setCargandoPermisoAdmin] = useState(false)

  const consultarPermisoAdmin = useCallback(async () => {
    setCargandoPermisoAdmin(true)
    try {
      const res = await suscripcionesApi.adminAccess()
      const permitido = Boolean(res?.can_manage_subscriptions)
      setPuedeGestionarSuscripciones(permitido)
      return permitido
    } catch {
      // Default seguro: bloquear acceso administrativo ante cualquier fallo.
      setPuedeGestionarSuscripciones(false)
      return false
    } finally {
      setCargandoPermisoAdmin(false)
    }
  }, [])

  useEffect(() => {
    let activo = true
    setSessionLostHandler(() => {
      setUsuario(null)
      setPuedeGestionarSuscripciones(false)
    })

    renovarSesion()
      .then(async (datos) => {
        const perfil = datos.user ?? (await authApi.me())
        if (!activo) return
        setUsuario(perfil)
        await consultarPermisoAdmin()
      })
      .catch(() => {
        setAccessToken(null)
        if (activo) {
          setUsuario(null)
          setPuedeGestionarSuscripciones(false)
        }
      })
      .finally(() => {
        if (activo) setCargando(false)
      })

    return () => {
      activo = false
    }
  }, [consultarPermisoAdmin])

  const abrirSesion = useCallback(async (datos) => {
    setAccessToken(datos.access)
    setUsuario(datos.user)
    await consultarPermisoAdmin()
    return datos.user
  }, [consultarPermisoAdmin])

  const iniciarSesion = useCallback(
    async (email, password) => abrirSesion(await authApi.login(email, password)),
    [abrirSesion],
  )

  const registrarse = useCallback(
    async ({ nombre, email, password }) =>
      abrirSesion(
        await authApi.register({
          full_name: nombre,
          email,
          password,
          accept_terms: true,
        }),
      ),
    [abrirSesion],
  )

  const cerrarSesion = useCallback(async () => {
    try {
      await authApi.logout()
    } catch {
      // Aunque el servidor falle, la sesi?n local se descarta igualmente.
    } finally {
      setAccessToken(null)
      setUsuario(null)
      setPuedeGestionarSuscripciones(false)
    }
  }, [])

  const value = useMemo(
    () => ({
      usuario,
      cargando,
      iniciarSesion,
      registrarse,
      cerrarSesion,
      puedeGestionarSuscripciones,
      cargandoPermisoAdmin,
      consultarPermisoAdmin,
    }),
    [usuario, cargando, iniciarSesion, registrarse, cerrarSesion, puedeGestionarSuscripciones, cargandoPermisoAdmin, consultarPermisoAdmin],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export default AuthProvider
