import { useEffect, useMemo, useState } from 'react'
import { useOutletContext } from 'react-router-dom'

import DashboardHeader from '../components/DashboardHeader'
import SummaryCard from '../components/SummaryCard'
import ReportsFilterBar from '../components/reports/ReportsFilterBar'
import IncomeExpenseChart from '../components/reports/IncomeExpenseChart'
import CategoryExpensesChart from '../components/reports/CategoryExpensesChart'
import BalanceEvolutionChart from '../components/reports/BalanceEvolutionChart'
import Rule503020Card from '../components/reports/Rule503020Card'
import MovementModal from '../components/MovementModal'

import { useMovimientos } from '../hooks/useMovimientos'
import { analiticaApi } from '../services/finance'
import { mensajeDeError } from '../services/api'
import {
  gastosPorCategoriaDesdeApi,
  mensualesDesdeApi,
  reglaReportesDesdeApi,
} from '../services/adapters'
import { formatearFecha, aFechaInput } from '../utils/format'

/** Presets de la barra de filtros -> parámetro `period` de la API. */
const PRESET_API = {
  'mes-actual': 'current_month',
  'mes-anterior': 'previous_month',
  'ultimos-3-meses': 'last_3_months',
  'ultimos-6-meses': 'last_6_months',
  'anio-actual': 'current_year',
  personalizado: 'custom',
}

/**
 * Reportes
 *
 * Módulo de inteligencia financiera. Todos los totales, agrupaciones y la
 * regla 50/30/20 se calculan en el backend (GET /reports/overview/), de modo
 * que coinciden exactamente con el Dashboard.
 */
function Reportes() {
  const { toggleSidebar } = useOutletContext()
  const { agregarMovimiento, version } = useMovimientos()

  const [modalNuevoMovimiento, setModalNuevoMovimiento] = useState(false)
  const [reporte, setReporte] = useState(null)
  const [error, setError] = useState(null)

  // Estado de filtros de período
  const [periodoFiltro, setPeriodoFiltro] = useState('mes-actual')
  const [fechaInicioCustom, setFechaInicioCustom] = useState(() => {
    const d = new Date()
    return aFechaInput(new Date(d.getFullYear(), d.getMonth(), 1))
  })
  const [fechaFinCustom, setFechaFinCustom] = useState(() => aFechaInput(new Date()))

  const rangoCustomValido = fechaInicioCustom && fechaFinCustom && fechaFinCustom >= fechaInicioCustom

  useEffect(() => {
    if (periodoFiltro === 'personalizado' && !rangoCustomValido) return undefined
    let activo = true
    const params = { period: PRESET_API[periodoFiltro] }
    if (periodoFiltro === 'personalizado') {
      params.from = fechaInicioCustom
      params.to = fechaFinCustom
    }
    analiticaApi
      .reportes(params)
      .then((datos) => {
        if (!activo) return
        setReporte(datos)
        setError(null)
      })
      .catch((e) => {
        if (activo) setError(mensajeDeError(e, 'No se pudo cargar el reporte.'))
      })
    return () => {
      activo = false
    }
  }, [periodoFiltro, fechaInicioCustom, fechaFinCustom, rangoCustomValido, version])

  const etiqueta = reporte?.period.label ?? 'Cargando…'
  const etiquetaRangoCompleto = reporte
    ? `${formatearFecha(`${reporte.period.from}T00:00:00`)} – ${formatearFecha(`${reporte.period.to}T00:00:00`)}`
    : ''

  const totalIngresos = Number(reporte?.summary.income_total) || 0
  const totalGastos = Number(reporte?.summary.expense_total) || 0
  const balancePeriodo = Number(reporte?.summary.net_balance) || 0
  const totalAhorradoPeriodo = Number(reporte?.summary.savings_total) || 0

  const datosEvolucion = useMemo(
    () => (reporte ? mensualesDesdeApi(reporte.monthly, reporte.balance_evolution) : []),
    [reporte],
  )
  const gastosPorCategoria = useMemo(
    () => (reporte ? gastosPorCategoriaDesdeApi(reporte.expenses_by_category) : []),
    [reporte],
  )
  const analisisRegla = useMemo(
    () => (reporte ? reglaReportesDesdeApi(reporte.rule_503020) : null),
    [reporte],
  )

  const handleCambioFechasCustom = (nuevaInicio, nuevaFin) => {
    setFechaInicioCustom(nuevaInicio)
    setFechaFinCustom(nuevaFin)
  }

  return (
    <>
      <DashboardHeader
        titulo="Reportes"
        onNuevoMovimiento={() => setModalNuevoMovimiento(true)}
        onToggleSidebar={toggleSidebar}
      />

      <div className="reports-page">
        {/* Barra de Filtros de Período */}
        <ReportsFilterBar
          periodoSeleccionado={periodoFiltro}
          onSelectPeriodo={setPeriodoFiltro}
          fechaInicioCustom={fechaInicioCustom}
          fechaFinCustom={fechaFinCustom}
          onChangeCustomDates={handleCambioFechasCustom}
          etiquetaRango={`${etiqueta} (${etiquetaRangoCompleto})`}
        />

        {error && (
          <div className="login-form__alert login-form__alert--error" role="alert">
            <span>{error}</span>
          </div>
        )}

        {/* Resumen Financiero del Período */}
        <section
          className="dashboard__summary reports-page__summary"
          aria-label="Resumen financiero del período"
        >
          <SummaryCard
            titulo="Total ingresos"
            subtitulo={`(${etiqueta})`}
            monto={totalIngresos}
            tendencia="positivo"
          />
          <SummaryCard
            titulo="Total gastos"
            subtitulo={`(${etiqueta})`}
            monto={totalGastos}
            tendencia="negativo"
          />
          <SummaryCard
            titulo="Balance neto"
            subtitulo="(ingresos - gastos)"
            monto={balancePeriodo}
            tendencia={balancePeriodo >= 0 ? 'positivo' : 'negativo'}
          />
          <SummaryCard
            titulo="Total ahorrado"
            subtitulo="(aportes del período)"
            monto={totalAhorradoPeriodo}
            tendencia="positivo"
            className="summary-card--balance"
          />
        </section>

        {/* Cuadrícula de Gráficos Analíticos */}
        <div className="reports-charts-grid">
          {/* Gráfico 1: Ingresos vs Gastos */}
          <IncomeExpenseChart datosMensuales={datosEvolucion} />

          {/* Gráfico 2: Gastos por categoría */}
          <CategoryExpensesChart
            categorias={gastosPorCategoria}
            totalGastos={totalGastos}
          />

          {/* Gráfico 3: Evolución del balance en el tiempo */}
          <BalanceEvolutionChart evolucionDatos={datosEvolucion} />

          {/* Gráfico 4: Análisis de la regla 50/30/20 */}
          {analisisRegla && <Rule503020Card analisis={analisisRegla} />}
        </div>
      </div>

      {/* Modal para crear movimiento si el usuario pulsa "+ Nuevo movimiento" desde el header */}
      <MovementModal
        isOpen={modalNuevoMovimiento}
        onClose={() => setModalNuevoMovimiento(false)}
        onSave={agregarMovimiento}
      />
    </>
  )
}

export default Reportes
