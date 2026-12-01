import { useState, useMemo, useCallback, useEffect } from 'react'
import { AhorroContext } from './ahorroContextInstance'
import { metasApi } from '../services/finance'
import { mensajeDeError } from '../services/api'
import { aporteDesdeApi, metaDesdeApi } from '../services/adapters'
import { useMovimientos } from '../hooks/useMovimientos'
import { aFechaInput } from '../utils/format'

/**
 * AhorroProvider
 *
 * Metas de ahorro y sus aportes desde la API. El ahorrado, restante, progreso
 * y estado se derivan en el backend de los movimientos `savings_transfer`;
 * "eliminar" una meta la archiva (conserva el historial).
 */
export function AhorroProvider({ children }) {
  const { version, invalidar } = useMovimientos()
  const [metas, setMetas] = useState([])
  const [resumenApi, setResumenApi] = useState(null)
  const [recarga, setRecarga] = useState(0)

  useEffect(() => {
    let activo = true
    ;(async () => {
      try {
        const datos = await metasApi.listar()
        const aportesPorMeta = await Promise.all(
          datos.results.map((g) =>
            metasApi.aportes(g.id).then((r) => r.results.map(aporteDesdeApi)),
          ),
        )
        if (!activo) return
        setMetas(datos.results.map((g, i) => metaDesdeApi(g, aportesPorMeta[i])))
        setResumenApi(datos.summary)
      } catch {
        if (activo) {
          setMetas([])
          setResumenApi(null)
        }
      }
    })()
    return () => {
      activo = false
    }
  }, [version, recarga])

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
    () => ({ metas, resumenMetas, crearMeta, editarMeta, eliminarMeta, registrarAporte }),
    [metas, resumenMetas, crearMeta, editarMeta, eliminarMeta, registrarAporte],
  )

  return <AhorroContext.Provider value={value}>{children}</AhorroContext.Provider>
}

export default AhorroProvider
