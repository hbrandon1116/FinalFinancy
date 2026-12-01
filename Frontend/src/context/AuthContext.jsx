import { useCallback, useEffect, useMemo, useState } from 'react'
import { AuthContext } from './authContextInstance'
import {
  renovarSesion,
  setAccessToken,
  setSessionLostHandler,
} from '../services/api'
import { authApi } from '../services/finance'

/**
 * AuthProvider
 *
 * Gestiona la sesión: al cargar la app intenta restaurarla con la cookie de
 * refresh (HttpOnly); el access token se guarda solo en memoria.
 */
export function AuthProvider({ children }) {
  const [usuario, setUsuario] = useState(null)
  const [cargando, setCargando] = useState(true)

  useEffect(() => {
    let activo = true
    setSessionLostHandler(() => setUsuario(null))

    renovarSesion()
      .then(async (datos) => {
        const perfil = datos.user ?? (await authApi.me())
        if (activo) setUsuario(perfil)
      })
      .catch(() => {
        setAccessToken(null)
        if (activo) setUsuario(null)
      })
      .finally(() => {
        if (activo) setCargando(false)
      })

    return () => {
      activo = false
    }
  }, [])

  const abrirSesion = useCallback((datos) => {
    setAccessToken(datos.access)
    setUsuario(datos.user)
    return datos.user
  }, [])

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
      // Aunque el servidor falle, la sesión local se descarta igualmente.
    } finally {
      setAccessToken(null)
      setUsuario(null)
    }
  }, [])

  const value = useMemo(
    () => ({ usuario, cargando, iniciarSesion, registrarse, cerrarSesion }),
    [usuario, cargando, iniciarSesion, registrarse, cerrarSesion],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export default AuthProvider
