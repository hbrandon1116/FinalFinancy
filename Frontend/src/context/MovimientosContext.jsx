import { useState, useMemo, useCallback, useEffect } from 'react'
import { MovimientosContext } from './movimientosContextInstance'
import { categoriasApi, movimientosApi } from '../services/finance'
import { mensajeDeError } from '../services/api'
import { categoriaDesdeApi, movimientoDesdeApi } from '../services/adapters'
import { aFechaInput } from '../utils/format'

const KIND = { ingreso: 'income', gasto: 'expense' }

/**
 * MovimientosProvider
 *
 * Carga categorías y movimientos (ingresos y gastos) UNA sola vez y expone las
 * mutaciones, que actualizan el estado local con la respuesta del servidor (no
 * se vuelve a descargar toda la lista). Cada cambio incrementa `version`, que
 * solo usan las vistas con datos calculados en el servidor (dashboard,
 * presupuestos, reportes). Las transferencias a ahorro viven en el módulo de
 * Ahorro.
 */
export function MovimientosProvider({ children }) {
  const [movimientos, setMovimientos] = useState([])
  const [categorias, setCategorias] = useState([])
  const [cargando, setCargando] = useState(true)
  const [errorCarga, setErrorCarga] = useState(null)
  const [version, setVersion] = useState(0)

  /** Avisa a las vistas dependientes de que los datos cambiaron. */
  const invalidar = useCallback(() => setVersion((v) => v + 1), [])

  useEffect(() => {
    let activo = true
    Promise.all([categoriasApi.listar(), movimientosApi.listar()])
      .then(([cats, movs]) => {
        if (!activo) return
        setCategorias(cats.results.map(categoriaDesdeApi))
        setMovimientos(
          movs.results
            .filter(
              (m) =>
                m.movement_type !== 'savings_transfer' &&
                m.movement_type !== 'savings_withdrawal',
            )
            .map(movimientoDesdeApi),
        )
        setErrorCarga(null)
      })
      .catch((error) => {
        if (activo) setErrorCarga(mensajeDeError(error, 'No se pudieron cargar tus datos.'))
      })
      .finally(() => {
        if (activo) setCargando(false)
      })
    return () => {
      activo = false
    }
    // Solo carga inicial: las mutaciones actualizan el estado local.
  }, [])

  /** Añade al estado una categoría creada desde otro módulo (p. ej. presupuestos). */
  const registrarCategoria = useCallback((creada) => {
    setCategorias((prev) =>
      prev.some((c) => c.id === creada.id) ? prev : [...prev, categoriaDesdeApi(creada)],
    )
  }, [])

  /**
   * Devuelve el id de la categoría con ese nombre y tipo; si no existe la crea
   * (la UI permite escribir una categoría nueva al registrar un movimiento).
   */
  const resolverCategoria = useCallback(
    async (nombre, tipo) => {
      const limpio = nombre.trim()
      const existente = categorias.find(
        (c) => c.tipo === tipo && c.nombre.toLowerCase() === limpio.toLowerCase(),
      )
      if (existente) return existente.id
      const creada = await categoriasApi.crear({ name: limpio, kind: KIND[tipo] })
      setCategorias((prev) => [...prev, categoriaDesdeApi(creada)])
      return creada.id
    },
    [categorias],
  )

  const agregarMovimiento = useCallback(
    async (nuevo) => {
      try {
        const tipo = nuevo.tipo === 'ingreso' ? 'ingreso' : 'gasto'
        const categoriaId = await resolverCategoria(nuevo.categoria || 'Otros gastos', tipo)
        const creado = await movimientosApi.crear({
          movement_type: KIND[tipo],
          amount: Number(nuevo.valor ?? nuevo.monto).toFixed(2),
          description: (nuevo.descripcion || nuevo.nombre || '').trim(),
          movement_date: aFechaInput(nuevo.fecha),
          category_id: categoriaId,
        })
        const item = movimientoDesdeApi(creado)
        setMovimientos((prev) => [item, ...prev])
        invalidar()
        return { ok: true, movimiento: item }
      } catch (error) {
        return { ok: false, error: mensajeDeError(error, 'No se pudo guardar el movimiento.') }
      }
    },
    [resolverCategoria, invalidar],
  )

  const editarMovimiento = useCallback(
    async (id, datos) => {
      try {
        const actual = movimientos.find((m) => m.id === id)
        const tipo = actual?.tipo ?? datos.tipo
        const categoriaId = await resolverCategoria(
          datos.categoria ?? actual?.categoria ?? '',
          tipo,
        )
        const editado = await movimientosApi.editar(id, {
          amount: Number(datos.valor ?? datos.monto ?? actual?.valor).toFixed(2),
          description: (datos.descripcion ?? datos.nombre ?? actual?.descripcion ?? '').trim(),
          movement_date: aFechaInput(datos.fecha ?? actual?.fecha),
          category_id: categoriaId,
        })
        const item = movimientoDesdeApi(editado)
        setMovimientos((prev) => prev.map((m) => (m.id === id ? item : m)))
        invalidar()
        return { ok: true }
      } catch (error) {
        return { ok: false, error: mensajeDeError(error, 'No se pudo actualizar el movimiento.') }
      }
    },
    [movimientos, resolverCategoria, invalidar],
  )

  const eliminarMovimiento = useCallback(
    async (id) => {
      try {
        await movimientosApi.eliminar(id)
        setMovimientos((prev) => prev.filter((m) => m.id !== id))
        invalidar()
        return { ok: true }
      } catch (error) {
        return { ok: false, error: mensajeDeError(error, 'No se pudo eliminar el movimiento.') }
      }
    },
    [invalidar],
  )

  const categoriasBase = categorias

  /** Nombres de todas las categorías (ingreso y gasto). */
  const categoriasDisponibles = useMemo(
    () => Array.from(new Set(categorias.map((c) => c.nombre))),
    [categorias],
  )

  const value = useMemo(
    () => ({
      movimientos,
      agregarMovimiento,
      editarMovimiento,
      eliminarMovimiento,
      categoriasDisponibles,
      categoriasBase,
      cargando,
      errorCarga,
      version,
      invalidar,
      registrarCategoria,
    }),
    [
      movimientos,
      agregarMovimiento,
      editarMovimiento,
      eliminarMovimiento,
      categoriasDisponibles,
      categoriasBase,
      cargando,
      errorCarga,
      version,
      invalidar,
      registrarCategoria,
    ],
  )

  return (
    <MovimientosContext.Provider value={value}>
      {children}
    </MovimientosContext.Provider>
  )
}

export default MovimientosProvider
