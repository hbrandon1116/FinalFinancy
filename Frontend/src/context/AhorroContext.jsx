import { useState, useMemo, useCallback, useEffect } from 'react'
import { AhorroContext } from './ahorroContextInstance'
import { fondosApi, metasApi } from '../services/finance'
import { mensajeDeError } from '../services/api'
import {
  aporteDesdeApi,
  fondoDesdeApi,
  metaDesdeApi,
  movimientoFondoDesdeApi,
} from '../services/adapters'
import { useMovimientos } from '../hooks/useMovimientos'
import { aFechaInput } from '../utils/format'

/**
 * AhorroProvider
 *
 * Metas de ahorro, sus aportes y el fondo principal, desde la API. El ahorrado,
 * restante, progreso y estado de las metas se derivan en el backend de los
 * movimientos `savings_transfer`; "eliminar" una meta la archiva (conserva el
 * historial). El fondo principal es independiente: no tiene meta ni plazo y
 * registra aportes (anulables) y retiros (inmutables).
 */
export function AhorroProvider({ children }) {
  const { invalidar } = useMovimientos()
  const [metasCrudas, setMetasApi] = useState([])
  const [resumenApi, setResumenApi] = useState(null)
  const [fondoApi, setFondoApi] = useState(() => fondoDesdeApi(null))
  const [recarga, setRecarga] = useState(0)
  // Historiales: se piden solo al abrir un detalle (no en la carga).
  const [aportesMetas, setAportesMetas] = useState({})
  const [movimientosFondo, setMovimientosFondo] = useState([])

  // Carga: 1 petición para las metas (ya trae contributions_count) y 1-2 para
  // el fondo. Los ingresos/gastos normales no alteran el ahorro, por lo que
  // NO se recarga cuando cambian los movimientos.
  useEffect(() => {
    let activo = true
    ;(async () => {
      const [resultadoMetas, resultadoFondo] = await Promise.allSettled([
        metasApi.listar(),
        (async () => {
          const datosFondo = await fondosApi.obtener()
          return datosFondo.initialized ? datosFondo : fondosApi.inicializar()
        })(),
      ])

      if (!activo) return
      if (resultadoMetas.status === 'fulfilled') {
        setMetasApi(resultadoMetas.value.results)
        setResumenApi(resultadoMetas.value.summary)
      } else {
        setMetasApi([])
        setResumenApi(null)
      }

      setFondoApi(
        fondoDesdeApi(
          resultadoFondo.status === 'fulfilled' ? resultadoFondo.value : null,
        ),
      )
    })()
    return () => {
      activo = false
    }
  }, [recarga])

  /** Carga el historial de aportes de una meta (al abrir su detalle). */
  const cargarAportesMeta = useCallback(async (id) => {
    try {
      const r = await metasApi.aportes(id)
      setAportesMetas((prev) => ({ ...prev, [id]: r.results.map(aporteDesdeApi) }))
    } catch {
      // El detalle sigue mostrándose sin historial si falla la carga.
    }
  }, [])

  /** Carga el historial combinado de aportes y retiros del fondo. */
  const cargarMovimientosFondo = useCallback(async () => {
    try {
      const r = await fondosApi.movimientos()
      setMovimientosFondo(r.results.map(movimientoFondoDesdeApi))
    } catch {
      // Sin historial si falla la carga.
    }
  }, [])

  const metas = useMemo(
    () => metasCrudas.map((g) => metaDesdeApi(g, aportesMetas[g.id] ?? [])),
    [metasCrudas, aportesMetas],
  )

  const fondo = useMemo(
    () => ({ ...fondoApi, movimientos: movimientosFondo }),
    [fondoApi, movimientosFondo],
  )

  const refrescar = useCallback(() => {
    setRecarga((n) => n + 1)
    invalidar()
  }, [invalidar])

  const crearMeta = useCallback(
    async ({ nombre, objetivo, fechaLimite, descripcion = '' }) => {
      try {
        await metasApi.crear({
          name: (nombre || '').trim(),
          description: (descripcion || '').trim() || null,
          target_amount: Number(objetivo).toFixed(2),
          deadline: aFechaInput(fechaLimite),
        })
        refrescar()
        return { ok: true }
      } catch (error) {
        return { ok: false, error: mensajeDeError(error, 'No se pudo crear la meta.') }
      }
    },
    [refrescar],
  )

  const editarMeta = useCallback(
    async (id, { nombre, objetivo, fechaLimite, descripcion = '' }) => {
      try {
        await metasApi.editar(id, {
          name: (nombre || '').trim(),
          description: (descripcion || '').trim() || null,
          target_amount: Number(objetivo).toFixed(2),
          ...(fechaLimite ? { deadline: aFechaInput(fechaLimite) } : {}),
        })
        refrescar()
        return { ok: true }
      } catch (error) {
        return { ok: false, error: mensajeDeError(error, 'No se pudo actualizar la meta.') }
      }
    },
    [refrescar],
  )

  const eliminarMeta = useCallback(
    async (id) => {
      try {
        await metasApi.archivar(id)
        refrescar()
        return { ok: true }
      } catch (error) {
        return { ok: false, error: mensajeDeError(error, 'No se pudo eliminar la meta.') }
      }
    },
    [refrescar],
  )

  const registrarAporte = useCallback(
    async (metaId, { valor, fecha, descripcion = '' }) => {
      try {
        const cuerpo = {
          amount: Number(valor).toFixed(2),
          movement_date: aFechaInput(fecha),
        }
        if ((descripcion || '').trim()) cuerpo.description = descripcion.trim()
        await metasApi.aportar(metaId, cuerpo)
        refrescar()
        return { ok: true }
      } catch (error) {
        return { ok: false, error: mensajeDeError(error, 'No se pudo registrar el aporte.') }
      }
    },
    [refrescar],
  )

  const registrarAporteFondo = useCallback(
    async ({ valor, fecha, descripcion = '' }) => {
      try {
        const cuerpo = {
          amount: Number(valor).toFixed(2),
          movement_date: aFechaInput(fecha),
        }
        if ((descripcion || '').trim()) cuerpo.description = descripcion.trim()
        await fondosApi.aportar(cuerpo)
        refrescar()
        return { ok: true }
      } catch (error) {
        return {
          ok: false,
          error: mensajeDeError(error, 'No se pudo registrar el aporte al fondo.'),
        }
      }
    },
    [refrescar],
  )

  const registrarRetiroFondo = useCallback(
    async ({ valor, fecha, descripcion }) => {
      try {
        await fondosApi.retirar({
          amount: Number(valor).toFixed(2),
          description: (descripcion || '').trim(),
          movement_date: aFechaInput(fecha),
        })
        refrescar()
        return { ok: true }
      } catch (error) {
        return {
          ok: false,
          error: mensajeDeError(error, 'No se pudo registrar el retiro del fondo.'),
        }
      }
    },
    [refrescar],
  )

  const anularAporteFondo = useCallback(
    async (id) => {
      try {
        await fondosApi.anularAporte(id)
        refrescar()
        return { ok: true }
      } catch (error) {
        return {
          ok: false,
          error: mensajeDeError(error, 'No se pudo anular el aporte al fondo.'),
        }
      }
    },
    [refrescar],
  )

  const resumenMetas = useMemo(
    () => ({
      totalAcumulado: Number(resumenApi?.total_saved) || 0,
      totalObjetivo: Number(resumenApi?.total_target) || 0,
      metasActivas: resumenApi?.goals_in_progress || 0,
      metasCompletadas: resumenApi?.goals_completed || 0,
      metasVencidas: resumenApi?.goals_expired || 0,
      totalMetas: resumenApi?.goals_total || 0,
    }),
    [resumenApi],
  )

  const value = useMemo(
    () => ({
      metas,
      resumenMetas,
      fondo,
      crearMeta,
      editarMeta,
      eliminarMeta,
      registrarAporte,
      registrarAporteFondo,
      registrarRetiroFondo,
      anularAporteFondo,
      cargarAportesMeta,
      cargarMovimientosFondo,
      versionAportes: recarga,
    }),
    [
      metas,
      resumenMetas,
      fondo,
      crearMeta,
      editarMeta,
      eliminarMeta,
      registrarAporte,
      registrarAporteFondo,
      registrarRetiroFondo,
      anularAporteFondo,
      cargarAportesMeta,
      cargarMovimientosFondo,
      recarga,
    ],
  )

  return <AhorroContext.Provider value={value}>{children}</AhorroContext.Provider>
}

export default AhorroProvider
