import { useState, useMemo, useCallback, useEffect } from 'react'
import { PresupuestosContext } from './presupuestosContextInstance'
import { categoriasApi, presupuestosApi } from '../services/finance'
import { mensajeDeError } from '../services/api'
import { presupuestoDesdeApi } from '../services/adapters'
import { useMovimientos } from '../hooks/useMovimientos'
import { obtenerClaveMes } from '../utils/format'

/**
 * PresupuestosProvider
 *
 * Presupuestos mensuales del período activo. El gastado, restante, porcentaje y
 * estado los calcula el backend (solo suma gastos de la categoría y del mes),
 * por lo que se recargan cada vez que cambian los movimientos.
 */
export function PresupuestosProvider({ children }) {
  const { categoriasBase, version, registrarCategoria } = useMovimientos()

  const [presupuestosDelPeriodo, setPresupuestosDelPeriodo] = useState([])
  const [resumenApi, setResumenApi] = useState(null)
  const [periodoActivo, setPeriodoActivo] = useState(() => obtenerClaveMes(new Date()))
  const [recarga, setRecarga] = useState(0)

  useEffect(() => {
    let activo = true
    presupuestosApi
      .listar(periodoActivo)
      .then((datos) => {
        if (!activo) return
        setPresupuestosDelPeriodo(datos.results.map(presupuestoDesdeApi))
        setResumenApi(datos.summary)
      })
      .catch(() => {
        if (activo) {
          setPresupuestosDelPeriodo([])
          setResumenApi(null)
        }
      })
    return () => {
      activo = false
    }
  }, [periodoActivo, version, recarga])

  const resolverCategoriaGasto = useCallback(
    async (nombre) => {
      const limpio = (nombre || '').trim()
      const existente = categoriasBase.find(
        (c) => c.tipo === 'gasto' && c.nombre.toLowerCase() === limpio.toLowerCase(),
      )
      if (existente) return existente.id
      const creada = await categoriasApi.crear({ name: limpio, kind: 'expense' })
      registrarCategoria(creada)
      return creada.id
    },
    [categoriasBase, registrarCategoria],
  )

  const agregarPresupuesto = useCallback(
    async ({ categoria, limite, mes }) => {
      try {
        const categoriaId = await resolverCategoriaGasto(categoria)
        await presupuestosApi.crear({
          category_id: categoriaId,
          period: mes.trim(),
          limit_amount: Number(limite).toFixed(2),
        })
        setRecarga((n) => n + 1)
        return { ok: true }
      } catch (error) {
        return {
          ok: false,
          error:
            error.code === 'duplicate_resource'
              ? `Ya existe un presupuesto para la categoría "${categoria}" en este período.`
              : mensajeDeError(error, 'No se pudo guardar el presupuesto.'),
        }
      }
    },
    [resolverCategoriaGasto],
  )

  const editarPresupuesto = useCallback(async (id, { limite, mes }) => {
    try {
      const cuerpo = {}
      if (limite !== undefined) cuerpo.limit_amount = Number(limite).toFixed(2)
      if (mes) cuerpo.period = mes.trim()
      await presupuestosApi.editar(id, cuerpo)
      setRecarga((n) => n + 1)
      return { ok: true }
    } catch (error) {
      return {
        ok: false,
        error:
          error.code === 'duplicate_resource'
            ? 'Ya existe otro presupuesto para esa categoría en el período seleccionado.'
            : mensajeDeError(error, 'No se pudo actualizar el presupuesto.'),
      }
    }
  }, [])

  const eliminarPresupuesto = useCallback(async (id) => {
    try {
      await presupuestosApi.eliminar(id)
      setRecarga((n) => n + 1)
      return { ok: true }
    } catch (error) {
      return { ok: false, error: mensajeDeError(error, 'No se pudo eliminar el presupuesto.') }
    }
  }, [])

  /** Totales del período calculados por el backend. */
  const resumenPeriodo = useMemo(() => {
    const presupuestado = Number(resumenApi?.budgeted_total) || 0
    const gastado = Number(resumenApi?.spent_total) || 0
    return {
      totalPresupuestado: presupuestado,
      totalGastado: gastado,
      totalDisponible: presupuestado - gastado,
      porcentajeGlobal: Math.round(resumenApi?.usage_percent || 0),
    }
  }, [resumenApi])

  /** Categorías de gasto disponibles para presupuestar. */
  const categoriasGastoDisponibles = useMemo(
    () => categoriasBase.filter((c) => c.tipo === 'gasto').map((c) => c.nombre),
    [categoriasBase],
  )

  const value = useMemo(
    () => ({
      presupuestos: presupuestosDelPeriodo,
      presupuestosDelPeriodo,
      resumenPeriodo,
      periodoActivo,
      setPeriodoActivo,
      agregarPresupuesto,
      editarPresupuesto,
      eliminarPresupuesto,
      categoriasGastoDisponibles,
    }),
    [
      presupuestosDelPeriodo,
      resumenPeriodo,
      periodoActivo,
      agregarPresupuesto,
      editarPresupuesto,
      eliminarPresupuesto,
      categoriasGastoDisponibles,
    ],
  )

  return (
    <PresupuestosContext.Provider value={value}>
      {children}
    </PresupuestosContext.Provider>
  )
}

export default PresupuestosProvider
